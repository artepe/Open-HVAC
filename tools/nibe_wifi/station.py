"""One serialised NIBE session. Control values and journal entries use raw integers."""
import json
import math
import os
import secrets
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from gateway import Gateway, GatewayError, POINTS, nibe_write
import s1255

ROOT = Path(__file__).resolve().parent

# Restrict the UI to comfort controls. Do not expose service or equipment modes.
EDITABLE = (47007, 47011, 47398, 47041)
TREND = (40004, 40071, 40152, 40013, 43009, 43136, 40008, 40012)
STALE = 30
S_TREND = (1, 5, 7, 8, 1046)
S_OVERVIEW = (*S_TREND, 1100, 1102, 1104)


class Problem(Exception):
    """A user-facing refusal. Codes are localized in the client."""


def profile(points=POINTS, editable=EDITABLE):
    return {r: dict(title=p.get("title") or p.get("label"), unit=p.get("unit") or "",
                    size=p["size"], factor=p["factor"], edit=r in editable, fc=p.get("fc"),
                    low=p.get("raw_min"), high=p.get("raw_max"), step=p.get("max_step_raw"),
                    choices=p.get("allowed_raw"), states=p.get("states"))
            for r, p in points.items()}


def allowed(reg, value, points=POINTS):
    p = points[reg]
    return (type(value) is int and p["raw_min"] <= value <= p["raw_max"]
            and ("allowed_raw" not in p or value in p["allowed_raw"]))


class Demo:
    """Synthetic points and a small heat response, never a network connection."""
    identity = "F1355-28"
    firmware = None

    def __init__(self):
        self.values = {int(r): p["raw_default"] for r, p in nibe_write.ALLOWLIST.items()}
        self.values.update({47007: 6, 47011: 1, 47398: 210, 47041: 1,
                            40011: 291, 40014: 478, 40015: 28, 40016: -29, 40017: 364,
                            40018: 728, 40085: -30, 40086: 359, 40087: 703, 40100: 29,
                            43091: 0, 43414: 4128, 43416: 3492, 43418: 12043, 43420: 9864,
                            43426: 60, 43427: 60, 43436: 57, 43437: 62, 43438: 75,
                            43439: 72, 45001: 0, 47394: 1})
        self.samples = {}
        self.start = time.monotonic()
        self.shift = 0

    def model(self, seconds):
        m = seconds / 60
        target = 349 + self.shift
        heat = 11 * math.sin(m * .68) + 6 * math.sin(m * 1.18) + 1.4 * math.cos(m * 2.45)
        supply = round(target + heat + 3 * math.cos(m * .32))
        ret = round(target - 58 + heat * .6 + 4 * math.sin(m * .81))
        return {40004: round(-46 - 5 * math.sin(m * .26) + 3 * math.sin(.9 * m)),
                40071: supply, 40008: supply + 2, 40152: ret, 40012: ret - 1,
                40013: round(513 - 8 * math.sin(m * .42) + 3 * math.sin(m * .85)),
                43009: target, 43136: round(412 + heat * 4 + 8 * math.cos(2.4 * m)),
                43005: round(-1480 - heat * 13)}

    def poll(self):
        now = time.monotonic()
        self.samples = {r: (x, now) for r, x in {**self.values, **self.model(now - self.start)}.items()}

    def read(self, reg, size):
        self.poll()
        if reg not in self.samples:
            raise Problem("demo_missing")
        return self.samples[reg][0]

    def write(self, reg, raw, size):
        self.values[reg] = raw
        self.shift = (self.values[47007] - 6) * 10 + (self.values[47011] - 1) * 15
        return True

    def close(self):
        pass


class SDemo(Demo):
    """Only simulate the selected S1255 points, in their own raw units."""
    identity = "S1255"

    def __init__(self):
        super().__init__()
        self.values = {9: 478, 10: 28, 11: -29, 12: 364, 13: 728, 14: 272, 16: 42,
                       34: 200, 38: 450, 40: 152, 96: 10, 853: 0, 2014: 429, 2196: 0,
                       39: 351, 86: 487, 1100: 1, 1102: 57, 1104: 75, 26: 6, 30: 1, 56: 1}

    def model(self, seconds):
        source = super().model(seconds)
        return {key: source[r] for key, r in zip((*S_TREND, 18), (40004, 40008, 40012, 40013, 43136, 43005))}

    def write(self, reg, raw, size):
        self.values[reg] = raw
        self.shift = (self.values[26] - 6) * 10 + (self.values[30] - 1) * 15
        return True


class Station:
    def __init__(self, directory, factory=Gateway):
        self.directory, self.factory = directory, factory
        self.lock = RLock()
        self.actor = None
        self.device = None
        self.last_write = -math.inf
        self.connect("demo")

    def connect(self, mode, ip="", unit=1, allow_changes=False):
        if (mode not in ("demo", "wifi", "sdemo", "s1255") or type(ip) is not str
                or type(allow_changes) is not bool):
            raise Problem("configuration")
        if self.device:
            self.device.close()
        self.device = None
        self.live = mode in ("wifi", "s1255")
        series_s = mode in ("sdemo", "s1255")
        self.mode, self.ip = mode, ip.strip() if self.live else ""
        self.unit = unit if mode == "s1255" and type(unit) is int else None
        self.can_write = mode != "s1255"
        self.points = s1255.POINTS if series_s else POINTS
        self.editable = s1255.EDITABLE if series_s else EDITABLE
        self.trend = S_TREND if series_s else TREND
        self.session = secrets.token_urlsafe(16)
        self.ticket = None
        self.entries = deque(maxlen=150)
        self.history = deque(maxlen=722)
        self.blocked = False
        self.last_sample = -math.inf
        if not self.live:
            self.device = SDemo() if series_s else Demo()
            now = int(time.time())
            for offset in range(-3600, 0, 5):
                row = self.device.model(offset)
                self.history.append([now + offset, *[row[r] for r in self.trend]])
        elif mode == "s1255":
            # Modbus does not authenticate a model. Require a deliberate selection,
            # successful reads and a separate opt-in before exposing adjustments.
            pump = s1255.S1255(self.ip, unit)
            try:
                for reg in S_TREND:
                    pump.read(reg, self.points[reg]["size"])
            except (GatewayError, OSError):
                pump.close()
                raise
            self.device = pump
            self.can_write = allow_changes
        else:
            self.device = self.factory(self.ip)

    def state(self, poll=True):
        d = self.device
        if d and poll:
            d.poll()
        now = time.monotonic()
        data = {r: [v, max(0, int(now - stamp))] for r, (v, stamp) in d.samples.items()
                if r in self.points} if d and d.identity else {}
        # A manually polled S-series value must not become a fresh point just
        # because the web view refreshed the on-screen ages.
        if self.last_sample == -math.inf or (self.mode != "s1255" and now - self.last_sample >= 5):
            self.history.append([int(time.time()), *[data[r][0] if r in data and data[r][1] < STALE
                                                       else None for r in self.trend]])
            self.last_sample = now
        return dict(session=self.session, mode=self.mode, ip=self.ip, online=d is not None,
                    identity=d.identity if d else None, firmware=d.firmware if d else None,
                    samples=data, trend=list(self.history), columns=self.trend, stale=STALE,
                    unit=self.unit, can_write=self.can_write, profile=profile(self.points, self.editable),
                    journal=list(self.entries), blocked=self.blocked)

    def record(self, action, status, **more):
        entry = dict(time=datetime.now(timezone.utc).isoformat(), status=status,
                     **{k: action[k] for k in ("reg", "before", "after")}, **more)
        self.entries.appendleft(entry)
        if self.live:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (self.directory / "changes.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(phone=self.actor, gateway=self.ip, unit=self.unit, model=self.device.identity, **entry)) + "\n")
                f.flush()
                os.fsync(f.fileno())

    def read(self, reg):
        if type(reg) is not int or reg not in self.points:
            raise Problem("unknown")
        if not self.device:
            raise Problem("offline")
        self.device.poll()
        if not self.device.identity:
            raise Problem("identity")
        try:
            raw = self.device.read(reg, self.points[reg]["size"])
        except (GatewayError, OSError):
            if self.mode == "s1255":
                # Require renewed consent after a transport failure. A new
                # socket at the same address may lead to a different device.
                self.can_write = False
                self.ticket = None
                self.device.samples.clear()
            raise
        if reg in self.editable and not allowed(reg, raw, self.points):
            raise Problem("invalid_current")
        return raw

    def preview(self, reg, before, after):
        self.ticket = None
        if self.blocked:
            raise Problem("blocked")
        if not self.can_write or type(reg) is not int or reg not in self.editable:
            raise Problem("readonly")
        if not allowed(reg, before, self.points) or not allowed(reg, after, self.points):
            raise Problem("range")
        if nibe_write.check(self.points[reg], before, after):
            raise Problem("step")
        if self.read(reg) != before:
            raise Problem("changed")
        self.ticket = dict(reg=reg, before=before, after=after,
                           code=secrets.token_urlsafe(24), deadline=time.monotonic() + 60)
        return {k: v for k, v in self.ticket.items() if k != "deadline"}

    def commit(self, code, confirm):
        a, self.ticket = self.ticket, None
        if (not self.can_write or not a or a["code"] != code or confirm is not True or
                time.monotonic() >= a["deadline"] or self.blocked):
            raise Problem("expired")
        if self.live and time.monotonic() - self.last_write < 3:
            raise Problem("rate")
        reg = a["reg"]
        if self.read(reg) != a["before"]:
            raise Problem("changed")
        if time.monotonic() >= a["deadline"]:
            raise Problem("expired")
        try:
            self.record(a, "pending")
        except OSError:
            self.entries.popleft()
            raise Problem("log")
        self.entries.popleft()
        if time.monotonic() >= a["deadline"]:
            try:
                self.record(a, "expired")
            except OSError:
                raise Problem("log")
            raise Problem("expired")
        if self.live:
            self.last_write = time.monotonic()
        self.blocked = True
        status, result = "uncertain", {}
        try:
            if self.device.write(reg, a["after"], self.points[reg]["size"]) is True:
                if self.live:
                    time.sleep(2)
                result["actual"] = self.read(reg)
                status = "verified" if result["actual"] == a["after"] else "mismatch"
        except (GatewayError, Problem, OSError):
            # A missing answer is not permission to transmit another write.
            pass
        try:
            self.record(a, status, **result)
        except OSError:
            raise Problem("log_after")
        if status != "verified":
            raise Problem(status)
        self.blocked = False

    def dispatch(self, path, body):
        with self.lock:
            if path == "profile":
                return profile(self.points, self.editable)
            if path == "state":
                return self.state()
            if body.get("session") != self.session:
                raise Problem("expired")
            if path == "connect":
                self.connect(body.get("mode"), body.get("ip", ""), body.get("unit", 1),
                             body.get("allow_changes", False))
            elif path == "update":
                if self.mode == "s1255":
                    for reg in S_OVERVIEW:
                        self.read(reg)
                    self.last_sample = -math.inf
            elif path == "read":
                self.read(body.get("reg"))
            elif path == "preview":
                return self.preview(body.get("reg"), body.get("before"), body.get("after"))
            elif path == "commit":
                self.commit(body.get("code"), body.get("confirm"))
                # The verified readback is the result. A later telemetry fault
                # must not turn it into an apparent failure of the write.
                return self.state(poll=False)
            else:
                raise Problem("unknown")
            return self.state()
