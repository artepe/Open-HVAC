"""Read-only Ouman C203 (Ouflex C) over the COM5 Mini USB service interface.

COM5 enumerates as a standard USB CDC ACM device (VID 0x2764, PID 0x1770,
"Ouman Oy" / "Ouman 6000"), so macOS creates /dev/cu.usbmodem* without a
driver. The controller answers a line-based text console at 115200 8N1:
a command ends with CR and each answer is one CRLF-terminated line.

Ouflex BA Tool reads process values with ``GETVALUESTRUCT <object> <property>``.
This module sends that command plus two identity reads documented by the
controller's own help text. It does not read the serial number, so saved
snapshots and exports carry no device identifier. Every other command, including all SET, file,
format, boot and firmware commands, is refused before it reaches the port.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading
import time

import serial
from serial.tools import list_ports

VID, PID = 0x2764, 0x1770
BAUD = 115200
MAP_VERSION = "1.5.4"
VALID = {"quick", "all"}

# Read-only allow-list. Anything else raises before a byte is written.
_ALLOWED = (
    re.compile(r"GETVALUESTRUCT [1-9][0-9]{0,4} [1-9][0-9]{0,4}"),
    re.compile(r"(FIRMWARE|READHWVER)"),
)
# Device object 1: description, model, application version, device type, platform version.
IDENTITY = ((28, "description"), (70, "model"), (12, "application"), (31, "device_type"),
            (630, "platform"), (629, "platform_build"))
# Quick read: sensors, valve and relay outputs, pumps, alarms, curves and main setpoints.
QUICK_TYPES = {6, 7, 9, 11, 14}
QUICK_ADDRESSES = {262, 278, 541, 272, 419, 331, 720, 753, 985, 1001, 270,
                   *range(1301, 1321), *range(1339, 1359)}


class Refused(ValueError):
    """The command is not a permitted read."""


class DeviceError(IOError):
    """The controller answered ERROR or an unexpected line."""


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def check(cmd):
    if not isinstance(cmd, str) or not any(r.fullmatch(cmd) for r in _ALLOWED):
        raise Refused("Vain lukukomennot ovat sallittuja: %r" % (cmd,))
    return cmd


def ports():
    out = []
    for p in list_ports.comports():
        if (p.vid, p.pid) == (VID, PID) and p.device.startswith("/dev/cu."):
            out.append({"port": p.device, "title": "C203 COM5 · " + p.device,
                        "product": p.product or "", "manufacturer": p.manufacturer or ""})
    return sorted(out, key=lambda x: x["port"])


def parse_struct(line, obj, prop):
    """Parse '<obj> <prop>:<type>#<flags>#<payload>' from GETVALUESTRUCT."""
    m = re.fullmatch(r"(\d+) (\d+):(\d+)#(\d+)#(.*)", line)
    if not m:
        raise DeviceError("Tuntematon vastaus: %r" % line[:80])
    if (int(m[1]), int(m[2])) != (obj, prop):
        raise DeviceError("Vastaus kuuluu toiselle pisteelle: %r" % line[:80])
    dtype, flags, payload = int(m[3]), int(m[4]), m[5]
    if dtype == 8:          # REAL, printed with three decimals
        value = float(payload.split("#", 1)[0])
    elif dtype == 29:       # integer / enumeration
        value = int(payload.split("#", 1)[0])
    elif dtype == 10:       # character string: {size#length#text}
        s = re.fullmatch(r"\{(\d+)#(\d+)#(.*)\}#?", payload)
        if not s or len(s[3]) != int(s[2]):
            raise DeviceError("Virheellinen merkkijono: %r" % line[:80])
        value = s[3]
    else:
        value = None        # kept raw; not yet observed on this controller
    return dict(type=dtype, flags=flags, value=value, raw=line)


class Session:
    """One open COM5 port, one command in flight."""

    def __init__(self, port, record=None, gap=0.03, timeout=2.5):
        self.port, self.record, self.gap, self.timeout = port, record, gap, timeout
        self.usb = None
        self.last = 0.0

    def __enter__(self):
        if not any(p["port"] == self.port for p in ports()):
            raise IOError("Porttia ei löydy tai se ei ole C203:n COM5 (2764:1770)")
        s = serial.Serial()
        s.port, s.baudrate, s.bytesize, s.parity, s.stopbits = self.port, BAUD, 8, "N", 1
        s.timeout, s.write_timeout = 0.05, 2
        s.xonxoff = s.rtscts = s.dsrdtr = False
        s.exclusive = True
        s.dtr, s.rts = True, False     # as Ouflex BA Tool: DTR on, RTS off
        s.open()
        self.usb = s
        return self

    def __exit__(self, *exc):
        if self.usb:
            self.usb.close()

    def _log(self, **kw):
        if self.record:
            self.record(dict(time=now(), **kw))

    def command(self, cmd, multiline=False):
        check(cmd)
        wait = self.last + self.gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.usb.reset_input_buffer()
        sent = time.monotonic()
        self.usb.write((cmd + "\r").encode("ascii"))
        self.usb.flush()
        data = bytearray()
        lines = []
        while time.monotonic() - sent < self.timeout:
            data.extend(self.usb.read(512))
            if len(data) > 8192:
                raise DeviceError("Liian pitkä vastaus")
            while b"\r\n" in data:
                raw, _, rest = bytes(data).partition(b"\r\n")
                data = bytearray(rest)
                line = raw.decode("cp1252", "replace").strip("\r\n")
                lines.append(line)
                if not multiline or line in ("OK", "ERROR"):
                    self.last = time.monotonic()
                    ms = round((self.last - sent) * 1000, 1)
                    self._log(cmd=cmd, reply=lines, ms=ms)
                    if lines[-1] == "ERROR":
                        raise DeviceError("ERROR")
                    return lines
        self._log(cmd=cmd, reply=lines, ms=None, error="timeout")
        raise TimeoutError("COM5-vastauksen aikakatkaisu (%s)" % cmd)

    def struct(self, obj, prop):
        line = self.command("GETVALUESTRUCT %d %d" % (obj, prop))[0]
        if line == "ERROR":
            raise DeviceError("ERROR")
        return parse_struct(line, obj, prop)


def identity(session):
    info = {}
    for prop, key in IDENTITY:
        try:
            info[key] = session.struct(1, prop)["value"]
        except DeviceError:
            info[key] = None
    lines = session.command("FIRMWARE", multiline=True)
    text = " ".join(lines)
    m = re.search(r"VER_([0-9.]+)", text)
    info["firmware"] = m[1] if m else None
    m = re.search(r"Build date:(\d\d:\d\d:\d\d) (\w{3}) +(\d+) (\d{4})", text)
    info["build"] = " ".join((m[2], m[3], m[4], m[1])) if m else None
    info["hardware"] = session.command("READHWVER")[0]
    return info


def decode(p, r):
    value = r["value"]
    text = ""
    enum = dict(item.split("=", 1) for item in p.get("enum", "").split(";") if "=" in item)
    if r["type"] == 29 and str(value) in enum:
        text = enum[str(value)]
    if p.get("pointtype") == 14:
        text = "Ei hälytystä" if value == 0 else "Hälytystila %s" % value
    return value, text


def selected(points, mode):
    usable = [p for p in points if p.get("objectid") and p.get("propertyid")]
    if mode == "all":
        return usable
    return [p for p in usable if p.get("pointtype") in QUICK_TYPES or p["address"] in QUICK_ADDRESSES]


def acquire(session, points, stop, progress):
    rows = []
    progress(0, len(points))
    for i, p in enumerate(points):
        if stop.is_set():
            raise InterruptedError("Luku keskeytettiin")
        row = dict(p, time=now(), raw="", type=None, value=None, text="", status="ok")
        try:
            r = session.struct(p["objectid"], p["propertyid"])
            row.update(raw=r["raw"], type=r["type"], flags=r["flags"])
            row["value"], row["text"] = decode(p, r)
            if r["value"] is None:
                row["status"] = "tyyppi %d" % r["type"]
        except DeviceError as exc:
            row["status"] = str(exc)
        rows.append(row)
        progress(i + 1, len(points))
    return rows


def snapshot(info, rows, mode, port, start, error, log):
    by = {r["address"]: r for r in rows}
    for reg, circuit in ((203, 262), (205, 262), (209, 278), (211, 278), (215, 541), (217, 541)):
        r = by.get(reg)
        if r and r["status"] == "ok":
            if by.get(circuit, {}).get("value") == 0:
                r["text"] = "Ei käytössä"
            elif r["value"] is not None and r["value"] <= -50:
                r["text"] = "Alarajalla"
    return dict(model="C203", version=MAP_VERSION, transport="COM5 USB", mode=mode, port=port,
                identity=info, start=start,
                end=now(), rows=rows, ok=sum(r["status"] == "ok" for r in rows),
                errors=sum(r["status"] != "ok" for r in rows), commands=len(log), error=error,
                log=log)


def save(path, data):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        os.chmod(temp, 0o600)
        json.dump(data, f, ensure_ascii=False)
    os.replace(temp, path)


class Service:
    """Service Pro back end: /api/c203usb/<action>."""

    def __init__(self, root, data):
        self.home = Path(data) / "C203-USB"
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        doc = json.loads((Path(root) / "c203.json").read_text(encoding="utf-8"))
        if doc["model"] != "C203" or doc["version"] != MAP_VERSION:
            raise ValueError("Väärä C203-kartta")
        self.points = doc["points"]
        if not any(p.get("objectid") for p in self.points):
            raise ValueError("C203-kartasta puuttuvat objektitunnukset")
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.job = None
        self.state = dict(running=False, done=0, total=0, error="", mode="quick")

    def progress(self, done, total):
        with self.lock:
            self.state.update(done=done, total=total)

    def worker(self, port, mode):
        log, rows, info, error = [], [], {}, ""
        start = now()
        try:
            with Session(port, log.append) as s:
                info = identity(s)
                if info.get("description") != "C203" or info.get("application") != MAP_VERSION:
                    raise ValueError("Laite ei ole C203 %s (laite: %s %s). Kartta ei sovi."
                                     % (MAP_VERSION, info.get("description"), info.get("application")))
                rows = acquire(s, selected(self.points, mode), self.stop, self.progress)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        try:
            result = snapshot(info, rows, mode, port, start, error, log)
            save(self.home / "latest.json", result)
            if not error:
                save(self.home / (mode + ".json"), result)
        except Exception as exc:
            error = "Tallennus epäonnistui. %s" % exc
        finally:
            with self.lock:
                self.state.update(running=False, error=error)

    def handle(self, action, d):
        if action == "ports":
            return {"ports": ports()}
        if action == "status":
            with self.lock:
                return dict(self.state)
        if action == "cancel":
            self.stop.set()
            return {"ok": True}
        if action == "result":
            mode = d.get("mode", "all")
            if mode not in VALID | {"latest"}:
                raise ValueError("Virheellinen tallenne")
            path = self.home / (mode + ".json")
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"rows": []}
        if action != "read":
            raise ValueError("Vain C203-luku on käytössä")
        mode, port = d.get("mode"), d.get("port")
        if mode not in VALID:
            raise ValueError("Virheellinen lukutapa")
        if not any(p["port"] == port for p in ports()):
            raise ValueError("Valittua C203 COM5 -porttia ei löydy")
        with self.lock:
            if self.state["running"]:
                raise RuntimeError("C203-luku on jo käynnissä")
            self.stop.clear()
            self.state = dict(running=True, done=0, total=0, error="", mode=mode)
            self.job = threading.Thread(target=self.worker, args=(port, mode), daemon=False)
            self.job.start()
            return dict(self.state)

    def close(self):
        self.stop.set()
        if self.job:
            self.job.join()
