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

ROOT = Path(__file__).resolve().parent

# Restrict the UI to comfort controls. Do not expose service or equipment modes.
EDITABLE = (47007, 47011, 47398, 47041)
TREND = (40004, 40071, 40152, 40013, 43009, 43136, 40008, 40012)
STALE = 30


class Problem(Exception):
    """A user-facing refusal. Codes are localized in the client."""


def profile():
    return {r: dict(title=p.get("title") or p.get("label"), unit=p.get("unit") or "",
                    size=p["size"], factor=p["factor"], edit=r in EDITABLE,
                    low=p.get("raw_min"), high=p.get("raw_max"), step=p.get("max_step_raw"),
                    choices=p.get("allowed_raw"), states=p.get("states"))
            for r, p in POINTS.items()}


def allowed(reg, value):
    p = POINTS[reg]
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


class Station:
    def __init__(self, directory, factory=Gateway):
        self.directory, self.factory = directory, factory
        self.lock = RLock()
        self.device = None
        self.last_write = -math.inf
        self.connect("demo")

    def connect(self, mode, ip=""):
        if mode not in ("demo", "wifi") or type(ip) is not str:
            raise Problem("configuration")
        if self.device:
            self.device.close()
        self.device = None
        self.mode, self.ip = mode, ip.strip() if mode == "wifi" else ""
        self.session = secrets.token_urlsafe(16)
        self.ticket = None
        self.entries = deque(maxlen=150)
        self.history = deque(maxlen=722)
        self.blocked = False
        self.last_sample = -math.inf
        if mode == "demo":
            self.device = Demo()
            now = int(time.time())
            for offset in range(-3600, 0, 5):
                row = self.device.model(offset)
                self.history.append([now + offset, *[row[r] for r in TREND]])
        else:
            self.device = self.factory(self.ip)

    def state(self, poll=True):
        d = self.device
        if d and poll:
            d.poll()
        now = time.monotonic()
        data = {r: [v, max(0, int(now - stamp))] for r, (v, stamp) in d.samples.items()
                if r in POINTS} if d and d.identity else {}
        if now - self.last_sample >= 5:
            self.history.append([int(time.time()), *[data[r][0] if r in data and data[r][1] < STALE
                                                       else None for r in TREND]])
            self.last_sample = now
        return dict(session=self.session, mode=self.mode, ip=self.ip, online=d is not None,
                    identity=d.identity if d else None, firmware=d.firmware if d else None,
                    samples=data, trend=list(self.history), columns=TREND, stale=STALE,
                    journal=list(self.entries), blocked=self.blocked)

    def record(self, action, status, **more):
        entry = dict(time=datetime.now(timezone.utc).isoformat(), status=status,
                     **{k: action[k] for k in ("reg", "before", "after")}, **more)
        self.entries.appendleft(entry)
        if self.mode == "wifi":
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (self.directory / "changes.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(gateway=self.ip, model=self.device.identity, **entry)) + "\n")
                f.flush()
                os.fsync(f.fileno())

    def read(self, reg):
        if type(reg) is not int or reg not in POINTS:
            raise Problem("unknown")
        if not self.device:
            raise Problem("offline")
        self.device.poll()
        if not self.device.identity:
            raise Problem("identity")
        raw = self.device.read(reg, POINTS[reg]["size"])
        if reg in EDITABLE and not allowed(reg, raw):
            raise Problem("invalid_current")
        return raw

    def preview(self, reg, before, after):
        self.ticket = None
        if self.blocked:
            raise Problem("blocked")
        if type(reg) is not int or reg not in EDITABLE:
            raise Problem("readonly")
        if not allowed(reg, before) or not allowed(reg, after):
            raise Problem("range")
        if nibe_write.check(POINTS[reg], before, after):
            raise Problem("step")
        if self.read(reg) != before:
            raise Problem("changed")
        self.ticket = dict(reg=reg, before=before, after=after,
                           code=secrets.token_urlsafe(24), deadline=time.monotonic() + 60)
        return {k: v for k, v in self.ticket.items() if k != "deadline"}

    def commit(self, code, confirm):
        a, self.ticket = self.ticket, None
        if (not a or a["code"] != code or confirm is not True or
                time.monotonic() >= a["deadline"] or self.blocked):
            raise Problem("expired")
        if self.mode == "wifi" and time.monotonic() - self.last_write < 3:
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
        if self.mode == "wifi":
            self.last_write = time.monotonic()
        self.blocked = True
        status, result = "uncertain", {}
        try:
            if self.device.write(reg, a["after"], POINTS[reg]["size"]) is True:
                if self.mode == "wifi":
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
                return profile()
            if path == "state":
                return self.state()
            if body.get("session") != self.session:
                raise Problem("expired")
            if path == "connect":
                self.connect(body.get("mode"), body.get("ip", ""))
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
