"""Temporary, opt-in phone display on a trusted private network.

The Wi-Fi listener uses the panel's in-process Monitor. It never opens a
serial port or accepts a target address, and has no access to the local
sharing controls. There is deliberately no password or TLS.
"""
from __future__ import annotations

from datetime import datetime
import ipaddress
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).parent
PRIVATE = tuple(ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
DURATION = 3600


def interface(value):
    """Only allow an exact interface address and a private IPv4 subnet."""
    if value == "auto":
        if sys.platform != "darwin":
            raise ValueError("Provide the Wi-Fi interface IPv4 address and prefix with --wifi IP/PREFIX")

        def ipconfig(*parts):
            return subprocess.check_output(["/usr/sbin/ipconfig", *parts], timeout=3, text=True,
                                           stderr=subprocess.DEVNULL).strip()

        value = ipconfig("getifaddr", "en0") + "/" + ipconfig("getoption", "en0", "subnet_mask")
    if "/" not in value:
        raise ValueError("The Wi-Fi address needs a subnet prefix")
    nic = ipaddress.IPv4Interface(value)
    if (not any(nic.network.subnet_of(net) for net in PRIVATE)
            or nic.ip in (nic.network.network_address, nic.network.broadcast_address)):
        raise ValueError("Use the host address on a private IPv4 network")
    return nic


def qr_png(url):
    """Generate a QR locally on a Mac with Swift. The URL also works on its own."""
    if sys.platform == "darwin" and shutil.which("swift"):
        try:
            if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=3).returncode:
                return None
            raw = subprocess.check_output(["swift", str(ROOT / "qr.swift"), url], timeout=30,
                                          stderr=subprocess.DEVNULL)
            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                return raw
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def public_state(state):
    """Drop the serial diagnostics and raw transaction history from the phone."""
    state["diag"] = None
    private = {"before", "after", "old_raw", "steps", "error", "log_error"}
    state["writes"]["journal"] = [{k: v for k, v in e.items() if k not in private}
                                  for e in state["writes"]["journal"]]
    return state


class PhoneShare:
    def __init__(self, value, local_server, handler):
        self.value = value
        self.nic = interface(value)
        self.server = ThreadingHTTPServer((str(self.nic.ip), local_server.server_port), handler)
        self.server.monitor = local_server.monitor
        self.server.phone = self
        self.url = f"http://{self.nic.ip}:{self.server.server_port}/"
        self.stop_event = threading.Event()
        self.closed = threading.Event()
        self.end = time.time() + DURATION
        self.deadline = time.monotonic() + DURATION
        self.qr = None
        self.wake = None

    def active(self):
        return not self.stop_event.is_set() and time.time() < self.end and time.monotonic() < self.deadline

    def allowed(self, remote, headers, method):
        host = f"{self.nic.ip}:{self.server.server_port}"
        origin = headers.get("Origin")
        if not self.active() or ipaddress.ip_address(remote) not in self.nic.network:
            return False
        return (headers.get("Host") == host and
                ((method == "GET" and origin is None) or origin == "http://" + host))

    def control(self):
        html = (ROOT / "wifi.html").read_text(encoding="utf-8")
        img = '<img src="/wifi-qr.png" alt="QR">' if self.qr else ""
        return (html.replace("@URL@", self.url).replace("@QR@", img)
                .replace("@END@", datetime.fromtimestamp(self.end).strftime("%H.%M"))).encode()

    def network_unchanged(self):
        try:
            return self.value != "auto" or interface("auto") == self.nic
        except (ValueError, OSError, subprocess.SubprocessError):
            return False

    def start(self):
        self.qr = qr_png(self.url)
        if sys.platform == "darwin" and os.path.isfile("/usr/bin/caffeinate"):
            try:
                self.wake = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-t", str(DURATION),
                                              "-w", str(os.getpid())])
            except OSError:
                pass
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        try:
            while self.active() and not self.stop_event.wait(3):
                if not self.network_unchanged():
                    break
        finally:
            self.stop_event.set()
            self.server.shutdown()
            self.server.server_close()
            if self.wake and self.wake.poll() is None:
                self.wake.terminate()
            self.closed.set()

    def close(self):
        self.stop_event.set()
        self.closed.wait(5)
