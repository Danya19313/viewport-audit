import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from audit import audit, parse_viewports, safe_url

ROOT = Path(__file__).resolve().parents[1]

class AuditTests(unittest.TestCase):
    def test_viewports(self):
        self.assertEqual(parse_viewports("320x568,390x844"), [(320,568),(390,844)])
        for value in ("0x900", "bad", "99999x99999"):
            with self.assertRaises(ValueError):
                parse_viewports(value)

    def test_safe_url(self):
        self.assertEqual(safe_url("https://example.test/a?token=abc#private"), "https://example.test/a")
        self.assertEqual(safe_url("https://user:pass@example.test:8443/a"), "https://example.test:8443/a")

    def test_http_and_blocked_requests(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path == "/":
                    self.send_response(200)
                    self.send_header("Content-Type","text/html")
                    self.end_headers()
                    port=self.server.server_port
                    self.wfile.write(f"""<!doctype html><meta name="viewport" content="width=device-width"><h1>HTTP fixture</h1>
<img alt="missing" src="/missing.png"><img alt="external" src="http://localhost:{port}/external">
<script>fetch('/write',{{method:'POST'}}).catch(()=>{{}})</script>""".encode())
                else:
                    self.send_error(404)
            def do_POST(self):
                requests.append("POST " + self.path)
                self.send_response(200)
                self.end_headers()
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1",0), Handler)
        th = threading.Thread(target=server.serve_forever,daemon=True)
        th.start()
        try:
            with TemporaryDirectory() as d:
                result = audit([f"http://127.0.0.1:{server.server_port}/"], [(390,844)], Path(d)/"http", executable=os.environ.get("CHROMIUM_EXECUTABLE"))["results"][0]
                self.assertIn("http-error", {i["code"] for i in result["issues"]})
                self.assertGreaterEqual(result["blocked_requests"],2)
                self.assertIn("/missing.png", requests)
                self.assertNotIn("/external", requests)
                self.assertNotIn("POST /write", requests)
        finally:
            server.shutdown()
            server.server_close()
            th.join()

    def test_browser_reports(self):
        with TemporaryDirectory() as d:
            output = Path(d) / "results"
            report = audit([str(ROOT/"fixtures/healthy.html"), str(ROOT/"fixtures/issues.html")], [(390,844), (1440,900)], output, executable=os.environ.get("CHROMIUM_EXECUTABLE"))
            self.assertEqual(len(report["results"]), 4)
            healthy, healthy_wide, broken, broken_wide = report["results"]
            self.assertEqual(healthy["issues"], [])
            self.assertEqual(healthy_wide["issues"], [])
            codes = {i["code"] for i in broken["issues"]}
            self.assertTrue({"horizontal-overflow","heading-count","broken-image","missing-alt","small-target","page-error"} <= codes, codes)
            self.assertNotIn("horizontal-overflow", {i["code"] for i in broken_wide["issues"]})
            for record in report["results"]:
                self.assertGreater((output/record["screenshot"]).stat().st_size, 1000)
            self.assertTrue((output / "index.html").exists())
            self.assertTrue((output / "report.json").exists())

if __name__ == "__main__":
    unittest.main()
