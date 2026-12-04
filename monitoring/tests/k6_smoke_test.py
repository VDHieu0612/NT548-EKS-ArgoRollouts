"""Run monitoring/load-testing/k6-load-test.js in Docker against a local fake backend.

  python -B monitoring/tests/k6_smoke_test.py [--image grafana/k6:0.54.0]

The fake backend (127.0.0.1, this process) answers 200 on /api/posts and 500 on /error, like
app/backend/server.js. Checks: good traffic passes MAX_ERROR_RATE, /error traffic crosses it
(k6 exit 99), the rate/duration caps and BASE_URL guard reject bad input (exit 107).
No Load Balancer or cluster is contacted. Exit 0 = PASS, 1 = FAIL, 2 = Docker/image unavailable.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading

SCRIPT = Path(__file__).resolve().parents[1] / "load-testing/k6-load-test.js"


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        code = 500 if self.path == "/error" else 200
        self.send_response(code)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


def k6(image, port, **env):
    command = ["docker", "run", "--rm", "-i", "--add-host", "host.docker.internal:host-gateway",
               "-e", f"BASE_URL=http://host.docker.internal:{port}"]
    for key, value in env.items():
        command += ["-e", f"{key}={value}"]
    command += [image, "run", "--quiet", "-"]
    result = subprocess.run(command, input=SCRIPT.read_text(encoding="utf8"), capture_output=True, text=True, timeout=180)
    return result.returncode, result.stdout + result.stderr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", default="grafana/k6:0.54.0")
    args = parser.parse_args(argv)
    try:
        subprocess.run(["docker", "image", "inspect", args.image], capture_output=True, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        print(f"BLOCKED: Docker or image {args.image} unavailable (docker pull {args.image}).", file=sys.stderr)
        return 2
    httpd = ThreadingHTTPServer(("0.0.0.0", 0), Backend)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    cases = [
        ("good traffic /api/posts within 5% errors", {"PATHS": "/api/posts", "RATE": "10", "DURATION": "5s", "MAX_ERROR_RATE": "0.05"}, 0, "0 out of"),
        ("50% /error crosses MAX_ERROR_RATE", {"PATHS": "/api/posts,/error", "RATE": "10", "DURATION": "5s", "MAX_ERROR_RATE": "0.05"}, 99, "have been crossed"),
        ("rate cap", {"RATE": "100"}, 107, "RATE must be an integer"),
        ("duration cap", {"DURATION": "2h"}, 107, "capped at 1h"),
        ("relative path rejected", {"PATHS": "api/posts"}, 107, "PATHS must be absolute"),
    ]
    failed = 0
    try:
        for name, env, code, text in cases:
            got, output = k6(args.image, port, **env)
            ok = got == code and text in output
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'}: {name} (exit {got}, expected {code})")
            if not ok:
                print(output[-1500:])
    finally:
        httpd.shutdown()
    print("PASS: k6 script smoke test" if not failed else f"FAIL: {failed} case(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
