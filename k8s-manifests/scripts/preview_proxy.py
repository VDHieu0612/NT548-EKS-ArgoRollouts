"""Local-only preview bridge: frontend port-forward for /, public Ingress for /api."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.parse
import urllib.request

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}


def serve(preview, api, port):
    p, a = urllib.parse.urlsplit(preview), urllib.parse.urlsplit(api)
    if p.scheme != "http" or p.hostname not in ("127.0.0.1", "localhost") or a.scheme not in ("http", "https"):
        raise ValueError("Preview must be a loopback port-forward; API must be an explicit http(s) Ingress URL.")
    if any(u.username or u.password or u.query or u.fragment or u.path not in ("", "/") for u in (p, a)):
        raise ValueError("Pass origins without credentials, paths, queries or fragments.")

    class Handler(BaseHTTPRequestHandler):
        def forward(self):
            if not self.path.startswith("/") or self.path.startswith("//"):
                self.send_error(400)
                return
            route = urllib.parse.urlsplit(self.path).path
            base = api if route == "/api" or route.startswith("/api/") else preview
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))) or None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            request = urllib.request.Request(base.rstrip("/") + self.path, data=body, headers=headers, method=self.command)
            try:
                response = urllib.request.urlopen(request, timeout=30)
            except urllib.error.HTTPError as error:
                response = error
            except urllib.error.URLError:
                self.send_error(502, "Check frontend port-forward and Ingress connectivity")
                return
            with response:
                data = response.read()
                self.send_response(response.status)
                for key, value in response.headers.items():
                    if key.lower() not in HOP:
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
        do_GET = do_POST = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = forward

        def log_message(self, *_):
            pass  # Do not log request data or credentials.

    print(f"Preview bridge listening only on http://127.0.0.1:{port}; Ctrl+C to stop.")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", default="http://127.0.0.1:8081")
    parser.add_argument("--api", required=True)
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    serve(args.preview, args.api, args.port)
