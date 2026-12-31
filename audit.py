"""Small, local-first responsive QA runner."""
import argparse
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, urljoin
from playwright.sync_api import sync_playwright

DEFAULT = "320x568,390x844,768x1024,1440x900"

def parse_viewports(value):
    sizes = []
    for item in value.split(","):
        match = re.fullmatch(r"(\d+)x(\d+)", item.strip())
        if not match:
            raise ValueError(f"Invalid viewport: {item}")
        w, h = map(int, match.groups())
        if not (200 <= w <= 3840 and 200 <= h <= 3840):
            raise ValueError("Viewport dimensions must be 200–3840 pixels")
        if (w, h) not in sizes:
            sizes.append((w, h))
    if len(sizes) > 20:
        raise ValueError("Maximum 20 viewports")
    return sizes

def safe_url(url):
    p = urlsplit(url)
    if p.scheme == "file":
        return Path(p.path).name
    if p.scheme in ("data", "blob"):
        return p.scheme + ":"
    return urlunsplit((p.scheme, p.netloc.rsplit("@", 1)[-1], p.path, "", ""))

def normalize(target):
    p = urlsplit(target)
    if p.scheme in ("https", "http"):
        if not p.hostname or p.username or p.password:
            raise ValueError("Use an HTTP(S) URL without embedded credentials")
        return target
    if p.scheme:
        raise ValueError("Use an HTTP(S) URL or a local HTML file path")
    path = Path(target).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Local target must be an HTML file")
    return path.as_uri()

def origin(url):
    p = urlsplit(url)
    return (p.scheme, p.hostname, p.port or (443 if p.scheme == "https" else 80))

DOM_CHECKS = """() => {
  const issues = [], add = (code, detail) => issues.push({code, detail});
  const visible = el => {const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';};
  const label = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '');
  const width = Math.max(document.documentElement.scrollWidth, document.body?.scrollWidth || 0);
  const viewport = document.documentElement.clientWidth;
  if (width > viewport + 2) add('horizontal-overflow', (width-viewport) + ' CSS px beyond viewport');
  const h1 = document.querySelectorAll('h1').length;
  if(h1 !== 1) add('heading-count', h1 + ' H1 elements; review structure');
  const imgs = [...document.images];
  const missing = imgs.filter(el => !el.hasAttribute('alt'));
  if(missing.length) add('missing-alt', missing.length + ' image(s) without alt attribute');
  const broken = imgs.filter(el => el.complete && el.naturalWidth === 0 && (el.currentSrc || el.getAttribute('src')));
  if(broken.length) add('broken-image', broken.length + ' image(s) completed without dimensions');
  const pending = imgs.filter(el => !el.complete && visible(el));
  if(pending.length) add('image-pending', pending.length + ' image(s) not loaded yet');
  if(viewport <= 768) {
    const small = [...document.querySelectorAll('button, input:not([type=hidden]), select, [role=button]')]
      .filter(el => visible(el) && !el.disabled && (el.getBoundingClientRect().width < 44 || el.getBoundingClientRect().height < 44));
    if(small.length) add('small-target', small.length + ' visible control(s) below 44×44 CSS px: ' + small.slice(0,5).map(label).join(', '));
  }
  return issues;
}"""

def audit(targets, sizes, output, *, executable=None, allow_external=False, timeout=15000):
    urls = [normalize(t) for t in targets]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = {"version":"0.1.0", "utc":datetime.now(timezone.utc).isoformat(),
              "allow_external":allow_external, "results":[]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        try:
            for n, url in enumerate(urls):
                for w,h in sizes:
                    row = {"target":safe_url(url), "viewport":f"{w}x{h}", "issues":[], "blocked_requests":0, "screenshot":None}
                    def add(code, detail):
                        item = {"code":code,"detail":str(detail)[:400]}
                        if item not in row["issues"] and len(row["issues"]) < 100:
                            row["issues"].append(item)
                    ctx = browser.new_context(viewport={"width":w,"height":h}, device_scale_factor=1, service_workers="block")
                    def route_request(route):
                        request = route.request
                        if request.method not in ("GET","HEAD"):
                            row["blocked_requests"] += 1
                            route.abort()
                        elif request.url.startswith(("http://","https://")) and not allow_external and origin(request.url) != origin(url):
                            row["blocked_requests"] += 1
                            route.abort()
                        else:
                            route.continue_()
                    ctx.route("**/*",route_request)
                    # Prevent WebSocket traffic. Playwright >=1.48 required.
                    ctx.route_web_socket("**/*", lambda ws: ws.close())
                    page = ctx.new_page()
                    page.set_default_timeout(timeout)
                    # Error messages can contain page data or tokens; only classify them.
                    page.on("pageerror", lambda _: add("page-error", "Uncaught JavaScript exception"))
                    page.on("response", lambda r: add("http-error", f"{r.status} {safe_url(r.url)}") if r.status >= 400 else None)
                    page.on("requestfailed", lambda r: add("request-failed", f"{r.resource_type}: {safe_url(r.url)}") if r.failure != "net::ERR_BLOCKED_BY_CLIENT" else None)
                    try:
                        page.goto(url, wait_until="load", timeout=timeout)
                        # Trigger nearby lazy images using bounded scrolling, not clicks.
                        for i in range(1,5):
                            page.evaluate("(y) => window.scrollTo(0,y)", i*h)
                            page.wait_for_timeout(120)
                        page.evaluate("window.scrollTo(0,0)")
                        page.wait_for_timeout(200)
                        for issue in page.evaluate(DOM_CHECKS):
                            add(issue["code"], issue["detail"])
                        shot = f"page-{n+1:02d}-{w}x{h}.png"
                        page.screenshot(path=str(output/shot), animations="disabled", timeout=timeout)
                        row["screenshot"] = shot
                    except Exception as exc:
                        add("audit-error", type(exc).__name__ + ": page load or inspection failed")
                    finally:
                        ctx.close()
                        report["results"].append(row)
        finally:
            browser.close()
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    render(report,output)
    return report

def render(report, output):
    esc = lambda x: html.escape(str(x),quote=True)
    sections = []
    for row in report["results"]:
        issues = "".join(f"<li><b>{esc(i['code'])}</b> {esc(i['detail'])}</li>" for i in row["issues"]) or "<li>No issues detected by this limited scan.</li>"
        shot = f'<a href="{esc(row["screenshot"])}"><img loading="lazy" src="{esc(row["screenshot"])}" alt="Viewport screenshot"></a>' if row["screenshot"] else "<p>No screenshot.</p>"
        sections.append(f"<article><h2>{esc(row['target'])} · {esc(row['viewport'])}</h2><p>{len(row['issues'])} findings · {row['blocked_requests']} blocked requests</p><ul>{issues}</ul>{shot}</article>")
    doc = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Viewport Audit report</title><style>body{max-width:1000px;padding:24px;margin:auto;font:16px/1.6 system-ui;color:#17233a;background:#edf1f8}article{padding:20px;margin:20px 0;background:white;border-radius:12px;overflow-wrap:anywhere}img{max-width:100%;max-height:700px;border:1px solid #d5dbe5}h2{font-size:20px}li{margin:4px 0}</style><h1>Viewport Audit</h1><p>Automated findings are review prompts, not accessibility certification or a complete QA pass.</p>"""
    (output/"index.html").write_text(doc+"".join(sections)+"</html>",encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets",nargs="+",help="Local HTML file(s) or HTTP(S) URL(s)")
    parser.add_argument("--viewports",default=DEFAULT)
    parser.add_argument("--out",required=True,help="New output directory")
    parser.add_argument("--executable",help="Optional Chromium executable")
    parser.add_argument("--allow-external",action="store_true",help="Allow third-party HTTP(S) GET/HEAD requests")
    args = parser.parse_args()
    try:
        sizes = parse_viewports(args.viewports)
        report = audit(args.targets,sizes,args.out,executable=args.executable,allow_external=args.allow_external)
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
    findings=sum(len(r["issues"]) for r in report["results"])
    blocked=sum(r["blocked_requests"] for r in report["results"])
    print(f"{len(report['results'])} viewport checks; {findings} findings; {blocked} blocked requests. Open {Path(args.out)/'index.html'}")
    return int(any(i["code"] == "audit-error" for r in report["results"] for i in r["issues"]))

if __name__ == "__main__":
    raise SystemExit(main())
