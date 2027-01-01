"""Run with python -m tools.eh203_panel --port /dev/cu.usbserial-..."""
from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
from pathlib import Path
import threading
import time
import webbrowser

from ouman_native.protocol import ProtocolError
from ouman_native.serial_client import Client
from .wifi import PhoneShare, public_state
from .display import archive, checked, demo_blocks, describe, sample, trend_row
from .programs import ACTIONS, write_action
from .writer import FIELDS, Journal, Simulated, WriteRefused, write_field

PUBLIC = {"/icon.svg": ("icon.svg", "image/svg+xml"), "/": ("emergency.html", "text/html"),
          "/en": ("index.html", "text/html"), "/emergency.js": ("emergency.js", "text/javascript"),
          "/emergency.css": ("emergency.css", "text/css"), "/panel.js": ("panel.js", "text/javascript"), "/lcd.js": ("lcd.js", "text/javascript"),
          "/panel.css": ("panel.css", "text/css")}
ROOT = Path(__file__).parent


class Paused(Exception):
    pass


class Monitor:
    def __init__(self, path, archive_data=None, paused=False, *, writes=False, journal=None, sim=None):
        self.port = path
        self.archive = archive_data
        self.lock = threading.Lock()
        self.io = threading.Lock()  # One serial user at a time: polling or a write.
        self.writes = writes
        self.journal = Journal(journal)
        self.sim = sim  # (Simulated, clock stamp) in demo mode
        self.revision = 0
        self.generation = 0
        self.needs_poll = False
        self.last_sample = 0
        self.at_clock = None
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
            version = 216 if self.sim else self.cache[1][8] if self.cache else 0
            return dict(**self.state, generation=self.generation, needs_poll=self.needs_poll, usb=self.port_present(), archive=bool(self.archive),
                        demo=self.port is None, revision=self.revision,
                        writes=dict(enabled=self.writes, simulated=self.sim is not None,
                                    fields={k: f.public(version) for k, f in FIELDS.items()},
                                    journal=self.journal.recent()),
                        paused=self.paused.is_set(),
                        history=list(self.history), wait=max(0, round(self.next_read-self.last_seen)))

    def progress(self, device, done, total):
        if self.paused.is_set():
            raise Paused
        self.publish(device=device, progress=[done, total])

    def poll(self):
        start = time.monotonic()
        self.publish(attempts=self.state["attempts"]+1, progress=[0, 0],
                     last_try=datetime.now().astimezone().isoformat())
        try:
            if not self.port_present():
                raise FileNotFoundError
            with self.io:
                # Take the cache and revision only once the port is ours: a write may have
                # finished while this poll waited, and its block must not be replaced by an
                # older copy.
                with self.lock:
                    revision = self.revision
                    # A zero timestamp invalidates the cache even on a freshly booted host.
                    full = (self.cache is None or self.needs_poll or self.last_full == 0
                            or start - self.last_full >= 120)
                    previous = None if full else self.cache
                data, at_clock, diag = sample(self.port, previous, self.progress)
                with self.lock:
                    stale = self.revision != revision
            if stale:
                raise Paused
            when = datetime.now().astimezone()
            view = describe(data, when, at_clock)
        except Paused:
            self.publish(progress=None)
            self.last_full = 0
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
            with self.lock:
                if revision != self.revision:
                    self.state.update(progress=None)
                    self.last_full = 0
                    self.wake.set()
                    return
                changed = not self.cache or self.cache[1] != data[1]
                self.last_sample = time.monotonic()
                if changed:
                    self.generation += 1
                    self.history.clear()
                if full or changed:
                    self.needs_poll = False
                    self.last_full = start
                    self.state.update(config_time=view["time"])
                self.cache = data
                self.at_clock = at_clock
                self.history.append(trend_row(view))
                self.state.update(view=view, rounds=self.state["rounds"]+1, error=None,
                                  progress=None, diag=diag)
            self.next_read = max(start+20, time.monotonic()+3)
        self.last_done = time.monotonic()

    def write(self, key, value, expected, undo=None, generation=None):
        if not self.writes:
            raise WriteRefused("Writes are off. Restart the panel without --read-only")
        special = key in ACTIONS
        if special and (undo or generation is None):
            raise WriteRefused("Read the controller first")

        def send(client, identity):
            if special:
                return write_action(client, identity, key, value, expected)
            return write_field(client, identity, key, value, expected, undo=undo)

        self.journal.ready()
        with self.io:
            if generation is not None and generation != self.generation:
                raise WriteRefused("A different controller answered. Reload the panel")
            if undo and undo.get("generation") != self.generation:
                raise WriteRefused("The controller changed after this edit")
            if self.sim:
                sim, stamp = self.sim
                identity = sim.blocks[1]
                entry = send(sim.client(checked), identity)
            else:
                if (not self.cache or self.needs_poll or self.paused.is_set() or self.state["error"]
                        or time.monotonic() - self.last_sample > 65):
                    raise WriteRefused("Read the controller first")
                if not self.port_present():
                    raise WriteRefused("Serial port unavailable")
                if not special and (key not in FIELDS or FIELDS[key].id not in self.cache):
                    raise WriteRefused("This setting is not writable")
                identity = self.cache[1]
                with Client(self.port, gap=0.5, strict=True, response_decoder=checked) as client:
                    entry = send(client, identity)
            entry = self.journal.add(dict(entry, simulated=bool(self.sim), generation=self.generation,
                                          undo_of=undo and undo["n"]))
            print(entry["time"], "WRITE", key, entry["old"], "->", entry["new"], entry["result"], flush=True)
            with self.lock:
                if self.sim:
                    if key == "sync_clock" and entry["result"] == "pending":
                        stamp = datetime.now().astimezone()
                        self.sim = (sim, stamp)
                    view = describe(sim.blocks, stamp, stamp)
                    self.archive = dict(self.archive, view=view)
                else:
                    # Do not relabel old measurements as new. Dependent blocks can change
                    # asynchronously, so wait for an entire fresh sample before another edit.
                    if entry["result"] == "verified" and not special:
                        data = dict(self.cache)
                        data[entry["id"]] = bytes.fromhex(entry["after"])
                        self.cache = data
                        when = datetime.fromisoformat(self.state["view"]["time"])
                        self.state.update(view=describe(data, when, self.at_clock))
                    self.needs_poll = True
                    self.last_full = 0
                    self.wake.set()
                self.revision += 1
        return entry

    def undo(self, n):
        entry = self.journal.get(n)
        if entry["result"] != "verified" or entry.get("action"):
            raise WriteRefused("Only verified changes can be undone")
        if any(e.get("undo_of") == n and e["result"] == "verified" for e in self.journal.recent(10**6)):
            raise WriteRefused("This change was already undone")
        return self.write(entry["key"], entry["old"], entry["new_raw"], undo=entry)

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

    def send_data(self, content, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def local(self):
        phone = getattr(self.server, "phone", None)
        if phone:
            return phone.allowed(self.client_address[0], self.headers, self.command)
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", "http://"+host) == "http://"+host

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        share = getattr(self.server, "share", None)
        if share and self.path == "/wifi":
            if share.active():
                return self.send_data(share.control(), "text/html")
            return self.send_data(b"Wi-Fi sharing has ended.", "text/plain")
        if share and share.active() and self.path == "/wifi-qr.png" and share.qr:
            return self.send_data(share.qr, "image/png")
        if self.path in PUBLIC:
            filename, mime = PUBLIC[self.path]
            return self.send_data((ROOT/filename).read_bytes(), mime)
        if self.path == "/api/state":
            data = self.server.monitor.snapshot()
            if getattr(self.server, "phone", None):
                data = public_state(data)
            elif share:
                data["sharing"] = share.active()
        elif self.path == "/api/archive" and self.server.monitor.archive:
            data = self.server.monitor.archive
        elif self.path == "/api/health":
            data = {"app": "openhvac-eh203-panel", "ui": 3, "demo": self.server.monitor.sim is not None}
        else:
            return self.send_error(404)
        self.send_data(json.dumps(data, ensure_ascii=False).encode())

    def do_POST(self):
        if self.path == "/wifi/stop":
            share = getattr(self.server, "share", None)
            if not share or not self.local() or not self.headers.get("Origin"):
                return self.send_error(403)
            share.stop_event.set()
            return self.send_data("<meta charset=utf-8><h2>Wi-Fi-jako suljettu.</h2>"
                                  "<a href='/'>Paikallinen varanäyttö</a>".encode(), "text/html")
        if not self.local() or self.headers.get("X-Panel") != "refresh":
            return self.send_error(403)
        if self.path in ("/api/write", "/api/undo"):
            return self.change()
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


    def change(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= 2048 or self.headers.get("Content-Type") != "application/json":
            return self.send_error(400)
        monitor = self.server.monitor
        try:
            body = json.loads(self.rfile.read(length))
            phone = getattr(self.server, "phone", None)
            if phone and (not phone.active() or not phone.network_unchanged()):
                return self.send_error(403)
            if self.path == "/api/undo":
                entry = monitor.undo(body.get("n"))
            else:
                entry = monitor.write(str(body["key"]), body["value"], str(body["expected"]),
                                      generation=body.get("generation"))
        except WriteRefused as err:
            return self.send_data(json.dumps({"error": str(err)}).encode(), status=409)
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
            return self.send_error(400)
        except (OSError, ValueError) as err:
            print(datetime.now().isoformat(), "WRITE FAILED", type(err).__name__, err, flush=True)
            message = "The controller did not respond." if isinstance(err, TimeoutError) else \
                "Serial communication failed. Nothing was confirmed."
            return self.send_data(json.dumps({"error": message}).encode(), status=502)
        if getattr(self.server, "phone", None):
            entry = {k: v for k, v in entry.items() if k not in
                     ("before", "after", "steps", "error", "old_raw", "new_raw")}
            if entry.get("log_error"):
                entry["log_error"] = True
        self.send_data(json.dumps(entry, ensure_ascii=False).encode())


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--port", help="explicit local serial port")
    source.add_argument("--demo", action="store_true", help="synthetic preview with no serial access")
    parser.add_argument("--wifi", nargs="?", const="auto", metavar="IP/PREFIX",
                        help="share for one hour without a password on a trusted LAN "
                             "(default interface en0 on macOS). Includes enabled writes")
    parser.add_argument("--http", type=int, default=8723)
    parser.add_argument("--recording", action="append", type=Path, default=[])
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--paused", action="store_true", help="wait for the start button before opening USB")
    parser.add_argument("--idle", type=int, default=0, help="exit after this many seconds without a browser")
    access = parser.add_mutually_exclusive_group()
    access.add_argument("--allow-writes", dest="allow_writes", action="store_true",
                        help="allow guarded setting changes on the controller (default)")
    access.add_argument("--read-only", dest="allow_writes", action="store_false",
                        help="disable setting changes on a real controller")
    parser.set_defaults(allow_writes=True)
    parser.add_argument("--journal", type=Path, default=Path.home()/".openhvac"/"eh203-writes.jsonl",
                        help="JSON Lines log of controller writes")
    return parser


def main():
    parser = make_parser()
    args = parser.parse_args()
    if args.wifi is not None and args.recording:
        parser.error("Recordings cannot be shared over Wi-Fi")
    if args.demo and args.recording:
        parser.error("Choose either --demo or --port with --recording")
    if not args.demo and (args.port == "auto" or not args.port):
        parser.error("Provide the serial device path")
    try:
        sim = None
        if args.demo:
            recorded, blocks, stamp = demo_blocks()
            sim = (Simulated(blocks), stamp)
        else:
            recorded = archive(args.recording)
    except (OSError, ValueError, KeyError, TypeError) as e:
        parser.error(f"Cannot load recording: {e}")
    with ThreadingHTTPServer(("127.0.0.1", args.http), Handler) as server:
        server.monitor = Monitor(args.port, recorded, args.paused or args.demo,
                                 writes=args.demo or args.allow_writes,
                                 journal=None if args.demo else args.journal, sim=sim)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if args.wifi is not None:
            try:
                server.share = PhoneShare(args.wifi, server, Handler)
                server.share.start()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                parser.error(f"Cannot start Wi-Fi sharing: {error}")
            print(f"Phone: {server.share.url} · no password · 1 hour · "
                  f"{'demo' if args.demo else 'writes enabled' if args.allow_writes else 'read only'}",
                  flush=True)
            url += "wifi"
            print(f"Local sharing controls: {url}", flush=True)
        threading.Thread(target=server.monitor.loop, args=(server, args.idle), daemon=True).start()
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if args.wifi is not None:
                server.share.close()


if __name__ == "__main__":
    main()
