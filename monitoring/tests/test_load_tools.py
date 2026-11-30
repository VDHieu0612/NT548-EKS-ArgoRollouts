"""Unit tests for traffic_split.py against a local in-process fake Prometheus.

  python -B -m unittest discover -s monitoring/tests -p "test_*.py" -v

Local only (127.0.0.1); no Load Balancer, cluster or Prometheus is contacted.
The k6 script is exercised separately by k6_smoke_test.py (needs Docker).
"""
import contextlib
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest
import urllib.parse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "load-testing"))
import traffic_split  # noqa: E402


@contextlib.contextmanager
def server(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


class Prometheus(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["query"][0]
        if 'status=~"5.."' in q:
            result = [{"metric": {"rollouts_pod_template_hash": "canary"}, "value": [0, "0.1"]}]
        elif "histogram_quantile" in q:
            result = [{"metric": {"rollouts_pod_template_hash": "canary"}, "value": [0, "0.2"]},
                      {"metric": {"rollouts_pod_template_hash": "stable"}, "value": [0, "NaN"]}]
        else:
            result = [{"metric": {"rollouts_pod_template_hash": "canary"}, "value": [0, "1"]},
                      {"metric": {"rollouts_pod_template_hash": "stable"}, "value": [0, "9"]}]
        body = json.dumps({"status": "success", "data": {"resultType": "vector", "result": result}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)


class TrafficSplit(unittest.TestCase):
    def test_queries_exclude_health_and_deduplicate_pods(self):
        for expr in traffic_split.queries("app", "1m").values():
            self.assertIn('route!="/health"', expr)
            self.assertIn('namespace="app"', expr)
            self.assertIn("max by (pod,", expr)

    def test_share_error_rate_and_p95(self):
        with server(Prometheus) as url:
            snap = traffic_split.snapshot(url, "app", "1m")
        rows = {r["revision"]: r for r in snap["revisions"]}
        self.assertAlmostEqual(snap["total_rps"], 10)
        self.assertAlmostEqual(rows["canary"]["share"], 0.1)
        self.assertAlmostEqual(rows["canary"]["error_rate"], 0.1)
        self.assertEqual(rows["stable"]["error_rate"], 0.0)
        self.assertAlmostEqual(rows["canary"]["p95_seconds"], 0.2)
        out = io.StringIO()
        traffic_split.render(snap, out=out)
        self.assertIn("10.00%", out.getvalue())
        self.assertIn("n/a", out.getvalue())

    def test_unreachable_prometheus_exits_1(self):
        with server(Prometheus) as url:
            pass
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(traffic_split.main(["--prometheus", url]), 1)

    def test_rejects_injection_in_arguments(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            traffic_split.main(["--namespace", 'app"} or vector(1) #'])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            traffic_split.main(["--window", "1m]) or vector(1"])


if __name__ == "__main__":
    unittest.main()
