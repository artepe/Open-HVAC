"""Run with python -m tools.eh203_panel --port /dev/cu.usbserial-..."""
from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import time
import webbrowser

from ouman_native.protocol import ProtocolError
from .display import archive, demo, describe, sample, trend_row

PUBLIC = {"/icon.svg": ("icon.svg", "image/svg+xml"), "/": ("index.html", "text/html"), "/panel.js": ("panel.js", "text/javascript"),
          "/panel.css": ("panel.css", "text/css")}
ROOT = Path(__file__).parent


class Paused(Exception):
    pass


class Monitor:
    def __init__(self, path, archive_data=None, paused=False):
        self.port = path
        self.archive = archive_data
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.paused = threading.Event()
        if paused:
            self.paused.set()
        self.last_seen = time.monotonic()
        self.last_full = self.next_read = self.last_done = 0
        self.cache = None
        self.history = deque(maxlen=1440)
        self.state = dict(view=None, error=None, progress=None, diag=None, rounds=0,
                          attempts=0, device=None, config_time=None, last_try=None)

    def publish(self, **kw):
        with self.lock:
            self.state.update(kw)

    def port_present(self):
        if self.port is None:
            return False
        if os.name == 'nt':
            from serial.tools.list_ports import comports
            return any(p.device.casefold() == self.port.casefold() for p in comports())
        return Path(self.port).exists()

    def snapshot(self):
        with self.lock:
            self.last_seen = time.monotonic()
            return dict(**self.state, usb=self.port_present(), archive=bool(self.archive),
                        demo=self.port is None,
                        paused=self.paused.is_set(),
                        history=list(self.history), wait=max(0, round(self.next_read-self.last_seen)))

    def progress(self, device, done, total):
        if self.paused.is_set():
            raise Paused
        self.publish(device=device, progress=[done, total])

    def poll(self):
        start = time.monotonic()
        full = self.cache is None or start-self.last_full >= 120
        self.publish(attempts=self.state["attempts"]+1, progress=[0, 0],
                     last_try=datetime.now().astimezone().isoformat())
        try:
            if not self.port_present():
                raise FileNotFoundError
            data, at_clock, diag = sample(self.port, None if full else self.cache, self.progress)
            when = datetime.now().astimezone()
            view = describe(data, when, at_clock)
        except Paused:
            self.publish(progress=None)
        except (OSError, ValueError) as err:
            if isinstance(err, FileNotFoundError):
                reason = "Serial port unavailable."
            elif isinstance(err, TimeoutError):
                reason = "The controller did not respond."
            elif isinstance(err, ProtocolError):
                reason = "Invalid EH-203 response."
            else:
                reason = "Cannot read the port. Check the adapter and close other readers."
            self.publish(error=reason, progress=None)
            self.last_full = 0
            self.next_read = time.monotonic()+12
            print(self.state["last_try"], type(err).__name__, str(err), flush=True)
        else:
            changed = not self.cache or self.cache[1] != data[1]
            with self.lock:
                if changed:
                    self.history.clear()
                if full or changed:
                    self.last_full = start
                    self.state.update(config_time=view["time"])
                self.cache = data
                self.history.append(trend_row(view))
                self.state.update(view=view, rounds=self.state["rounds"]+1, error=None,
                                  progress=None, diag=diag)
            self.next_read = max(start+20, time.monotonic()+3)
        self.last_done = time.monotonic()

    def loop(self, server, idle):
        while True:
            now = time.monotonic()
            if idle and now-self.last_seen > idle:
                server.shutdown()
                return
            if not self.paused.is_set() and (now >= self.next_read or
                                            (self.wake.is_set() and now-self.last_done > 2)):
                if self.wake.is_set():
                    self.last_full = 0
                self.wake.clear()
                self.poll()
            else:
                time.sleep(0.25)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_data(self, content, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def local(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", "http://"+host) == "http://"+host

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        if self.path in PUBLIC:
            filename, mime = PUBLIC[self.path]
            return self.send_data((ROOT/filename).read_bytes(), mime)
        if self.path == "/api/state":
            data = self.server.monitor.snapshot()
        elif self.path == "/api/archive" and self.server.monitor.archive:
            data = self.server.monitor.archive
        elif self.path == "/api/health":
            data = {"app": "openhvac-eh203-panel"}
        else:
            return self.send_error(404)
        self.send_data(json.dumps(data, ensure_ascii=False).encode())

    def do_POST(self):
        if not self.local() or self.headers.get("X-Panel") != "refresh":
            return self.send_error(403)
        if self.server.monitor.port is None:
            return self.send_error(403)
        if self.path == "/api/pause":
            self.server.monitor.paused.set()
        elif self.path == "/api/refresh":
            self.server.monitor.wake.set()
            self.server.monitor.paused.clear()
        else:
            return self.send_error(404)
        self.send_data(b'{}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--port", help="explicit local serial port")
    source.add_argument("--demo", action="store_true", help="synthetic preview with no serial access")
    parser.add_argument("--http", type=int, default=8723)
    parser.add_argument("--recording", action="append", type=Path, default=[])
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--paused", action="store_true", help="wait for the start button before opening USB")
    parser.add_argument("--idle", type=int, default=0, help="exit after this many seconds without a browser")
    args = parser.parse_args()
    if args.demo and args.recording:
        parser.error("Choose either --demo or --port with --recording")
    if not args.demo and (args.port == "auto" or not args.port):
        parser.error("Provide the serial device path")
    try:
        recorded = demo() if args.demo else archive(args.recording)
    except (OSError, ValueError, KeyError, TypeError) as e:
        parser.error(f"Cannot load recording: {e}")
    with ThreadingHTTPServer(("127.0.0.1", args.http), Handler) as server:
        server.monitor = Monitor(args.port, recorded, args.paused or args.demo)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        threading.Thread(target=server.monitor.loop, args=(server, args.idle), daemon=True).start()
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
