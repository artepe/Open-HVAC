"""One short-lived phone session on the Mac's private Tailscale interface."""
import base64
import ipaddress
import json
import os
import re
from pathlib import Path
import subprocess
import threading
import time

from station import Problem
from s1255 import S1255

CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
NET = ipaddress.ip_network("100.64.0.0/10")


def route(ip):
    # Validate exactly as for a real connection, without opening a socket.
    target = S1255(ip).ip
    try:
        table = subprocess.check_output(["/sbin/route", "-n", "get", target], timeout=3, text=True)
    except (OSError, subprocess.SubprocessError):
        raise Problem("route")
    interface = re.search(r"interface:\s+(\w+)", table)
    if not interface:
        raise Problem("route")
    name = interface.group(1)
    return dict(interface=name, tunnel=bool(re.fullmatch(r"utun[0-9]+", name)))


def devices():
    try:
        data = json.loads(subprocess.check_output([CLI, "status", "--json"], timeout=5,
                                                  env=dict(os.environ, TAILSCALE_BE_CLI="1")))
        local = ipaddress.ip_address(data["Self"]["TailscaleIPs"][0])
        if local not in NET or data["BackendState"] != "Running":
            raise ValueError()
        peers = {}
        for peer in data["Peer"].values():
            if peer.get("OS") not in ("iOS", "android", "Android") or not peer.get("Online"):
                continue
            for addr in peer.get("TailscaleIPs") or []:
                if ipaddress.ip_address(addr) in NET:
                    peers[addr] = peer["HostName"]
        return str(local), peers
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        raise Problem("tailscale")


def qr(url):
    helper = Path(__file__).resolve().parent.parent.parent / "MacOS" / "PairQR"
    try:
        png = subprocess.check_output([str(helper)], input=url.encode(), timeout=4)
        return "data:image/png;base64," + base64.b64encode(png).decode()
    except (OSError, subprocess.SubprocessError):
        raise Problem("qr")


class Mobile:
    def __init__(self, station, factory):
        self.station = station
        self.factory = factory
        self.active = None

    def stop(self, expected=None):
        with self.station.lock:
            current = self.active
            if current and (expected is None or expected is current):
                self.active = None
                current.timer.cancel()
                current.shutdown()
                current.server_close()

    def control(self, path, body):
        # Called under the station lock. Never let a shared session switch pumps.
        s = self.station
        if path == "phones":
            return devices()[1]
        if path == "stop":
            self.stop()
            return {}
        if s.mode not in ("sdemo", "s1255") or not s.device or s.blocked:
            raise Problem("offline")
        host, peers = devices()
        addr = body.get("phone")
        if type(addr) is not str or addr not in peers:
            raise Problem("phone")
        write = body.get("write") is True
        if write and not s.can_write:
            raise Problem("readonly")
        self.stop()
        try:
            phone = self.factory(s, host, addr)
        except OSError:
            raise Problem("tailscale")
        try:
            code = qr(f"http://{phone.host}/#{phone.key}")
        except Exception:
            phone.server_close()
            raise
        phone.write_access = write
        phone.bound_session = s.session
        phone.deadline = time.time() + 1800
        phone.timer = threading.Timer(1800, self.stop, args=(phone,))
        phone.timer.daemon = True
        self.active = phone
        threading.Thread(target=phone.serve_forever, args=(0.1,), daemon=True).start()
        phone.timer.start()
        return dict(qr=code, until=phone.deadline)

    def dispatch(self, http, path, body):
        s = self.station
        with s.lock:
            if http.peer:
                if (http is not self.active or time.time() >= http.deadline or
                        s.session != http.bound_session or
                        path not in ("state", "read", "update", "preview", "commit")):
                    raise Problem("denied")
                if not http.write_access and path in ("preview", "commit"):
                    raise Problem("readonly")
                s.actor = http.peer
                try:
                    result = s.dispatch(path, body)
                finally:
                    s.actor = None
                if "can_write" in result:
                    result["can_write"] &= http.write_access
                    result["until"] = http.deadline
                return result
            if path == "route":
                return route(body.get("ip"))
            if path in ("phones", "share", "stop", "connect"):
                if body.get("session") != s.session:
                    raise Problem("expired")
                if path != "connect":
                    return self.control(path, body)
                self.stop()
            return s.dispatch(path, body)
