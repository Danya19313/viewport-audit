# Viewport Audit

A small, local-first browser QA utility for web designers and developers. It visits local HTML files or HTTP(S) pages at selected viewport sizes, saves viewport screenshots and generates a reviewable HTML report plus machine-readable JSON.

**Status:** initial experimental version (0.1.0, 2026-12-31). Created with AI assistance for Daniil Marukov's web-design workflow. External adoption and long-term maintenance are not yet established. This package is independent of client websites and contains only synthetic fixtures.

## Getting started

Requires Python 3.10+ and Chromium through Playwright. In a terminal (macOS/Linux):

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python audit.py fixtures/healthy.html fixtures/issues.html --out demo
open demo/index.html  # macOS; otherwise open the file in your browser
```

Audit your own website:

```sh
python audit.py https://example.com/ https://example.com/catalog --viewports 320x568,390x844,768x1024,1440x900 --out my-report
```

Use a new report directory each time. If you have a compatible local Chromium executable, pass `--executable /path/to/chromium`.

## Checks

- Document horizontal overflow; missing or multiple H1 headings.
- Broken/pending images and missing alt attributes.
- Uncaught JavaScript exceptions, failed requests and HTTP errors.
- Controls below a 44×44 CSS pixel comfort target on narrow screens.
- Full viewport screenshot, HTML and JSON per route/size.

No click, form submission, or checkout automation. A bounded scroll triggers nearby lazy images. Fresh Chromium contexts are used for each viewport. WebSockets and non-GET/HEAD intercepted requests are blocked, and external HTTP(S) requests are blocked by default. Some sites may therefore look incomplete; review blocked request counts. `--allow-external` permits external HTTP(S) GET/HEAD traffic.

**Scope and privacy:** Run only on pages you are authorized to inspect. This tool is not a network security sandbox; even a GET or page script can have effects. Do not audit sensitive sessions or pages that expose personal data. Screenshots, URL paths and visible identifiers can contain confidential material; review locally before sharing. Query strings, fragments and URL credentials are omitted from recorded URL fields, but sensitive information may still appear in paths or page content.

Findings are heuristics, not accessibility compliance, a physical-device test, a performance benchmark, or substitute for human QA. The runner does not check all links, workflows, visual quality, or all lazy-loaded assets. A missing alt attribute does not assess alt quality; 44 px is a review threshold rather than a compliance verdict. Exit code 1 indicates an inspection failure, not ordinary findings.

## Tests

```sh
python -m unittest discover -s tests -v
```

Set `CHROMIUM_EXECUTABLE` to test against a compatible executable. Fixtures are intentionally healthy and intentionally broken. The test suite verifies screenshot creation, reports and detection behavior on local documents.

## Possible next steps

Actual users could validate common layouts, test WebKit, request actionable element locators, and report false positives. A maintainer can triage real issues and add regression fixtures. These are plans, not commitments or established usage.

## License

MIT. See LICENSE.
