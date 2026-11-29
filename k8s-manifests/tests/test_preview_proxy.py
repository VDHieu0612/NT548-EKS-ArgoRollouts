from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import preview_proxy


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servers = []
        cls.threads = []
        def upstream(label):
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                    payload = label.encode() + b":" + self.path.encode() + b":" + body
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                do_POST = do_GET
                def log_message(self, *_):
                    pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            cls.servers.append(server)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            cls.threads.append(thread)
            return f"http://127.0.0.1:{server.server_port}"
        frontend, api = upstream("preview"), upstream("api")
        created = threading.Event()
        def capture(address, handler):
            server = ThreadingHTTPServer(address, handler)
            cls.servers.append(server)
            cls.origin = f"http://127.0.0.1:{server.server_port}"
            created.set()
            return server
        cls.mock = patch.object(preview_proxy, "ThreadingHTTPServer", capture)
        cls.mock.start()
        worker = threading.Thread(target=preview_proxy.serve, args=(frontend, api, 0), daemon=True)
        worker.start()
        cls.threads.append(worker)
        if not created.wait(5):
            raise RuntimeError("Preview bridge did not start")

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()
        for thread in cls.threads:
            thread.join(timeout=5)
        cls.mock.stop()

    def test_ui_routes_to_preview(self):
        with urllib.request.urlopen(self.origin + "/details/demo", timeout=5) as response:
            self.assertEqual(response.read(), b"preview:/details/demo:")

    def test_api_with_query_routes_to_ingress(self):
        with urllib.request.urlopen(self.origin + "/api?demo=1", timeout=5) as response:
            self.assertEqual(response.read(), b"api:/api?demo=1:")

    def test_api_post_preserves_body(self):
        request = urllib.request.Request(self.origin + "/api/posts", data=b'{"demo":true}', method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.read(), b'api:/api/posts:{"demo":true}')

    def test_remote_preview_origin_is_rejected(self):
        with self.assertRaises(ValueError):
            preview_proxy.serve("http://external.example.invalid", "http://api.example.invalid", 0)


if __name__ == "__main__":
    unittest.main()
