#!/usr/bin/env python3
"""Loopback HTTP interface to one local station, with a random per-launch capability."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sys
import threading
import webbrowser

from mobile import Mobile
from station import GatewayError, Problem, ROOT, Station

FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, payload, mime="application/json"):
        if mime == "application/json":
            payload = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "frame-ancestors 'none'; form-action 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in FILES:
            return self.send(404, {})
        name, mime = FILES[self.path]
        self.send(200, (ROOT / "static" / name).read_bytes(), mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host or
                self.headers.get("Origin") != "http://" + self.server.host or
                self.headers.get_content_type() != "application/json" or
                not hmac.compare_digest(self.headers.get("X-Session", "").encode(), self.server.key.encode())):
            return self.send(403, dict(error="denied"))
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048 or not self.path.startswith("/api/"):
                raise ValueError()
            body = json.loads(self.rfile.read(length))
            if type(body) is not dict:
                raise ValueError()
        except (ValueError, RecursionError):
            return self.send(400, dict(error="configuration"))
        try:
            answer = self.server.mobile.dispatch(self.server, self.path[5:], body)
        except Problem as exc:
            return self.send(409, dict(error=str(exc)))
        except GatewayError as exc:
            return self.send(409, dict(error="gateway", detail=str(exc)))
        self.send(200, answer)


class ServiceHTTP(ThreadingHTTPServer):
    def verify_request(self, request, address):
        request.settimeout(10)
        return not self.peer or self.peer == address[0]


def make_server(station, port=0, host="127.0.0.1", peer=None, mobile=None):
    server = ServiceHTTP((host, port), Handler)
    server.host = f"{host}:{server.server_port}"
    server.peer = peer
    def factory(s, address, phone):
        return make_server(s, 0, address, phone, server.mobile)
    server.mobile = mobile or Mobile(station, factory)
    server.key = secrets.token_urlsafe(32)
    server.station = station
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", action="store_true", help="Exit on stdin EOF (macOS launcher)")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    base = Path.home() / ("Library/Application Support" if sys.platform == "darwin" else ".local/share")
    station = Station(base / "NIBE Service Pro")
    if args.app:
        station.connect("sdemo")
    with make_server(station, args.port) as http:
        url = f"http://{http.host}/#{http.key}"
        print(url, flush=True)
        if args.app:
            def watch():
                sys.stdin.buffer.read()
                http.shutdown()
            threading.Thread(target=watch, daemon=True).start()
        elif not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            http.mobile.stop()
            with station.lock:
                if station.device:
                    station.device.close()


if __name__ == "__main__":
    main()
