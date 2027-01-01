"""Loopback entry point for the public Studio build, without a private Service Pro template."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from eh203_tool import EH203  # noqa: E402

PANEL = ROOT / "eh203" / "tools" / "eh203_panel"
FILES = {
    "/eh203.js": ROOT / "eh203.js",
    "/eh203-lcd.js": ROOT / "eh203-lcd.js",
    "/eh203.css": ROOT / "eh203.css",
    "/eh203/emergency.js": PANEL / "emergency.js",
    "/eh203/emergency.css": PANEL / "emergency.css",
    "/eh203/panel.css": PANEL / "panel.css",
}
TOKEN = secrets.token_urlsafe(32)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, code, payload, kind="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def valid(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid():
            return self.send(403, {})
        if self.path in ("/", "/eh203"):
            html = (ROOT / "eh203.html").read_bytes().replace(b"__TOKEN__", TOKEN.encode())
            return self.send(200, html, "text/html")
        if self.path in FILES:
            kind = "text/javascript" if self.path.endswith(".js") else "text/css"
            return self.send(200, FILES[self.path].read_bytes(), kind)
        return self.send(404, {})

    def do_POST(self):
        if (not self.valid() or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}"
                or self.headers.get("X-OpenHVAC-Token") != TOKEN):
            return self.send(403, {})
        if not self.path.startswith("/api/eh203/"):
            return self.send(404, {})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 4096:
                return self.send(400, {})
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                return self.send(400, {})
            result = self.server.panel.handle(self.path.removeprefix("/api/eh203/"), body)
        except (ValueError, KeyError, TypeError) as error:
            return self.send(400, {"error": str(error)})
        except OSError:
            return self.send(503, {"error": "Local service unavailable"})
        self.send(200, result)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False
    request_queue_size = 32

    def get_request(self):
        connection, peer = super().get_request()
        connection.settimeout(5)
        return connection, peer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--watch-parent", action="store_true")
    args = parser.parse_args()
    data = Path(os.environ.get("OPENHVAC_DATA", Path.home() / "Library/Application Support/OpenHVAC Service Pro"))
    data.mkdir(parents=True, exist_ok=True)
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        server.panel = EH203(data)

        def stop(*_):
            threading.Thread(target=server.shutdown, daemon=True).start()

        def watch():
            sys.stdin.buffer.read(1)
            stop()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        if args.watch_parent:
            threading.Thread(target=watch, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Open HVAC Service Pro:", url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        finally:
            server.server_close()
            server.panel.stop_child()


if __name__ == "__main__":
    main()
