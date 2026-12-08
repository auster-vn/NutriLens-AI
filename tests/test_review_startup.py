import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread


def test_review_waits_for_schema_and_scan_before_serving():
    path = Path(__file__).parents[1] / "infra/review/serve.py"
    spec = importlib.util.spec_from_file_location("review_startup", path)
    startup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(startup)
    calls = []

    class WarmingService(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            self.send_response(503 if calls.count(self.path) == 1 else 200)
            self.end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), WarmingService) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_port
            startup.wait_until_ready([], [(port, "/health/ready"), (port, "/scan")], timeout=5)
        finally:
            server.shutdown()
            thread.join()
    assert calls == ["/health/ready", "/health/ready", "/scan", "/health/ready", "/scan"]
