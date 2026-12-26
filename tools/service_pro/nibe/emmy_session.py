#!/usr/bin/env python3
"""Session holder for the NIBE EMMY COM USB service console (USB 03eb:6119).

One process opens the console once and keeps the port open until the device
leaves the bus, that is until the cable is unplugged or the heat pump
restarts. Service Pro starts it detached, so quitting the app leaves the port
open. Requests arrive on a Unix socket, one JSON object per connection.

Measured on macOS with an F1345-30, display software 8670R2, 2026-12-15:

* Closing the port makes the kernel send a CDC SEND_BREAK request. The firmware
  stalls it. Later control requests then time out until the device drops off
  the bus. This process therefore never closes the port while the device is
  present.
* The first open after each enumeration sends SET_LINE_CODING, also when the
  speed is kept (an open with no speed change took 2.2 s, 2026-12-15 17:22).
  Mostly the firmware completes it within milliseconds. When it does not, the
  macOS timeout is 2 s, so the open itself takes over 2 s, and the device left
  the bus about 15 s later. An open slower than SLOW_OPEN therefore stops the
  session before anything else is sent: no termios change, no RTS, no CRLF.
  The port stays open until the device is gone.
* The open keeps the speed and switches the tty to raw mode only, so no
  further SET_LINE_CODING is needed.
* The caller passes a minimum device age, read from the IORegistry session
  ID. Of the opens measured, every one that failed followed a wedge or a cable
  replug; age alone did not decide it (361 s failed, 362 s and 605 s worked).
* A reply of 64 bytes or more can stay in the device until the next request.
  One request line carries at most five registers, which keeps every reply
  below 64 bytes.
* Raising RTS arms the console. A bus reset while armed leaves the console
  deaf until the pump restarts. The console is armed only during a request and
  disarmed afterwards (RTS low, then CRLF).

Read verbs: b RV QR AI RI RL. The only write is WI to a register that the
register file marks writable, within its range, followed by a readback. RM and
WM are never sent.
"""
from __future__ import annotations

import argparse
import array
import ctypes
import errno
import fcntl
import glob
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import termios
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

VERSION = "20261216.2"
VID, PID = 0x03EB, 0x6119
CRLF = b"\r\n"
MAX_LINE = 61
BATCH = 5
TIMEOUT = 3.0
READ_VERBS = frozenset({"b", "RV", "QR", "AI", "RI", "RL"})
FIRST, LAST = 30000, 49999
INT = re.compile(rb"-?\d{1,11}")
TOKEN = re.compile(rb"[A-Za-z0-9:./+-]{1,16}")
EEPROM = (40969, 40965, 40967)
WRITE_GAP = 2.0
MAX_WRITES = 200
MAX_REQUEST = 1000
SLOW_OPEN = 1.0     # s; a completed SET_LINE_CODING takes milliseconds, a lost one 2 s
ARM_WAIT = 0.2      # after raising RTS, as in the upstream client
DISARM_WAIT = 0.1   # after the disarm CRLF
QUIET = 0.05        # drain: stop after this long without input


class ConsoleError(RuntimeError):
    pass


class DeviceGone(ConsoleError):
    pass


class SlowOpen(ConsoleError):
    """The open waited for a control request the device did not complete."""


GONE = (errno.ENXIO, errno.ENODEV, errno.EIO)


@contextmanager
def usb_io():
    """Turn the errors of a vanished USB device into DeviceGone."""
    try:
        yield
    except OSError as e:
        if e.errno in GONE:
            raise DeviceGone(f"USB device gone ({e.strerror})") from e
        raise


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- device

def _mach_age(ticks: int) -> float:
    lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
    lib.mach_absolute_time.restype = ctypes.c_uint64

    class Timebase(ctypes.Structure):
        _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]

    tb = Timebase()
    lib.mach_timebase_info(ctypes.byref(tb))
    return (lib.mach_absolute_time() - ticks) * tb.numer / tb.denom / 1e9


def parse_ioreg(text: str) -> list[dict]:
    """Return the EMMY COM USB devices in `ioreg -r -c IOUSBHostDevice -l -w0` output."""
    nodes, cur = [], None
    for line in text.splitlines():
        m = re.search(r"\+-o (.+?)  <class (\w+)", line)
        if m:
            cur = {"name": m[1], "class": m[2]}
            nodes.append(cur)
            continue
        m = re.search(r'"([^"]+)" = (.*)$', line)
        if m and cur is not None and m[1] not in cur:
            cur[m[1]] = m[2].strip()
    found = []
    for n in nodes:
        if n["class"] != "IOUSBHostDevice":
            continue
        try:
            if (int(n.get("idVendor", -1)), int(n.get("idProduct", -1))) != (VID, PID):
                continue
            session = int(n["sessionID"])
        except (KeyError, ValueError):
            continue
        serial = n.get("USB Serial Number", "").strip('"')
        found.append({"name": n["name"].split("@")[0], "serial": serial, "session": session,
                      "location": n.get("locationID", "")})
    return found


def find_device() -> dict | None:
    """The single EMMY COM device with its callout port and seconds since enumeration."""
    out = subprocess.run(["/usr/sbin/ioreg", "-r", "-c", "IOUSBHostDevice", "-l", "-w0"],
                         capture_output=True, text=True, timeout=15, check=False).stdout
    devs = parse_ioreg(out)
    if not devs:
        return None
    if len(devs) > 1:
        raise ConsoleError("More than one NIBE EMMY COM device. Connect only one.")
    dev = devs[0]
    ports = sorted(p for p in glob.glob("/dev/cu.usbmodem*")
                   if dev["serial"] and p.startswith("/dev/cu.usbmodem" + dev["serial"]))
    dev["port"] = ports[0] if len(ports) == 1 else None
    dev["age"] = round(_mach_age(dev["session"]), 1)
    return dev


# ---------------------------------------------------------------- console

class Console:
    """Raw-fd EMMY console. Callers hold `armed()` around every request."""

    def __init__(self, port: str, log):
        self.port, self.log = port, log
        self.fd: int | None = None
        self.armed = False
        self.failed = False

    def open(self) -> None:
        r = subprocess.run(["/usr/sbin/lsof", "-t", self.port, self.port.replace("/cu.", "/tty.")],
                           capture_output=True, text=True, timeout=30, check=False)
        if r.returncode not in (0, 1) or r.stdout.strip():
            raise ConsoleError(f"The USB port is in use ({r.stdout.split() or r.returncode})")
        t0 = time.monotonic()
        self.fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        took = time.monotonic() - t0
        self.log("opened", ms=round(took * 1000, 1))
        if took > SLOW_OPEN:
            # The device did not complete the open's SET_LINE_CODING. Any further
            # control request (termios, RTS) would only queue behind it, so send none.
            self.log("open-slow", ms=round(took * 1000, 1))
            raise SlowOpen(f"The device did not complete the open's control request ({took:.1f} s), so nothing was "
                           "sent to the console. Wait until the device leaves the bus, or unplug the cable.")
        self.armed = True  # the kernel raises DTR and RTS on open
        fcntl.ioctl(self.fd, termios.TIOCEXCL)
        attrs = termios.tcgetattr(self.fd)
        self.log("termios", iflag=attrs[0], oflag=attrs[1], cflag=attrs[2], lflag=attrs[3],
                 ispeed=attrs[4], ospeed=attrs[5])
        cc = list(attrs[6])
        cc[termios.VMIN] = cc[termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW,
                          [0, 0, attrs[2] | termios.CREAD | termios.CLOCAL, 0, attrs[4], attrs[5], cc])
        m = self.modem()
        if not (m["rts"] and m["dtr"]):
            self.lines(rts=True, dtr=True)
        time.sleep(ARM_WAIT)
        self.drain("open")

    # -- low level
    def modem(self) -> dict:
        flags = array.array("i", [0])
        with usb_io():
            fcntl.ioctl(self.fd, termios.TIOCMGET, flags, True)
        return {"rts": bool(flags[0] & termios.TIOCM_RTS), "dtr": bool(flags[0] & termios.TIOCM_DTR)}

    def lines(self, rts=None, dtr=None) -> None:
        for on, bit in ((dtr, termios.TIOCM_DTR), (rts, termios.TIOCM_RTS)):
            if on is not None:
                with usb_io():
                    fcntl.ioctl(self.fd, termios.TIOCMBIS if on else termios.TIOCMBIC, struct.pack("i", bit))

    def _outq(self) -> int:
        n = array.array("i", [0])
        with usb_io():
            fcntl.ioctl(self.fd, termios.TIOCOUTQ, n, True)
        return n[0]

    def _write(self, payload: bytes, timeout: float = 1.0) -> None:
        end = time.monotonic() + timeout
        view = memoryview(payload)
        while view:
            if time.monotonic() > end:
                raise ConsoleError(f"Write stuck, {len(view)} bytes left")
            try:
                with usb_io():
                    view = view[os.write(self.fd, view):]
            except BlockingIOError:
                select.select([], [self.fd], [], 0.05)
        while self._outq():
            if time.monotonic() > end:
                raise ConsoleError("The output buffer did not drain")
            time.sleep(0.005)

    def _read(self, wait: float) -> bytes:
        if not select.select([self.fd], [], [], wait)[0]:
            return b""
        try:
            with usb_io():
                data = os.read(self.fd, 4096)
        except BlockingIOError:
            return b""
        if not data:
            raise DeviceGone("USB device gone (EOF)")
        return data

    def drain(self, why: str) -> bytes:
        data, quiet = b"", time.monotonic() + QUIET
        while time.monotonic() < quiet:
            chunk = self._read(max(0.0, quiet - time.monotonic()))
            if chunk:
                data += chunk
                quiet = time.monotonic() + QUIET
        if data:
            self.log("unsolicited", data, why=why)
        return data

    def arm(self) -> None:
        self.lines(rts=True, dtr=True)
        if not self.modem()["rts"]:
            raise ConsoleError("RTS did not rise")
        self.armed = True
        time.sleep(ARM_WAIT)
        self.drain("arm")

    def disarm(self) -> None:
        self.lines(rts=False)
        if self.modem()["rts"]:
            raise ConsoleError("RTS stayed high")
        self._write(CRLF)
        time.sleep(DISARM_WAIT)
        self.drain("disarm")
        self.armed = False
        self.log("disarm")

    @contextmanager
    def session(self):
        if not self.armed:
            self.arm()
        try:
            yield
        finally:
            self.disarm()

    # -- one command
    def cmd(self, line: str, lines: int = 1, write: bool = False) -> list[bytes]:
        if self.failed:
            raise ConsoleError("The console is out of sync. Resync first.")
        verb = line.split(" ", 1)[0]
        if not (verb in READ_VERBS or (write and verb == "WI")):
            raise ConsoleError(f"Command {verb!r} is not allowed")
        if len(line) > MAX_LINE or not line.isascii() or "\r" in line or "\n" in line:
            raise ConsoleError(f"Invalid command line {line!r}")
        if not self.armed:
            raise ConsoleError("The console is not armed")
        self.drain("before-" + verb)
        payload = line.encode("ascii") + CRLF
        t0 = time.monotonic()
        self.log("tx", payload)
        try:
            self._write(payload)
        except ConsoleError:
            self.failed = True
            raise
        buf, out = b"", []
        while len(out) < lines:
            left = TIMEOUT - (time.monotonic() - t0)
            if left <= 0:
                self.failed = True
                self.log("timeout", buf, line=line)
                raise ConsoleError(f"No reply to {line!r}")
            buf += self._read(min(left, 0.2))
            while CRLF in buf and len(out) < lines:
                ln, buf = buf.split(CRLF, 1)
                out.append(ln)
        if buf:
            self.log("extra", buf)
        self.log("rx", CRLF.join(out) + CRLF, ms=round((time.monotonic() - t0) * 1000, 1))
        return out

    def bad(self, what: str, reply) -> None:
        self.failed = True
        self.log("bad-reply", what=what, reply=repr(reply))
        raise ConsoleError(f"Unexpected reply to {what}: {reply!r}")

    def resync(self) -> bool:
        """RV until a valid reply arrives, at most three times. A stuck reply arrives first."""
        for _ in range(3):
            self.failed = False
            try:
                if re.fullmatch(rb"-?\d+, *-?\d+, *-?\d+", self.cmd("RV")[0]):
                    self.log("resync-ok")
                    return True
            except DeviceGone:
                raise
            except ConsoleError:
                pass
            time.sleep(0.5)
        self.failed = True
        return False

    # -- typed commands
    def ident(self) -> dict:
        (ln,) = self.cmd("b")
        m = re.fullmatch(rb"(\d{1,3}), version: *(\S+), *(.+?) *", ln)
        if not m:
            self.bad("b", ln)
        (rv,) = self.cmd("RV")
        if not re.fullmatch(rb"-?\d+, *-?\d+, *-?\d+", rv):
            self.bad("RV", rv)
        (qr,) = self.cmd("QR")
        if not re.fullmatch(rb"[0-9A-Za-z]{4,24}", qr):
            self.bad("QR", qr)
        return {"brand": int(m[1]), "version": m[2].decode(), "product": m[3].decode(),
                "rv": [int(x) for x in rv.split(b",")], "qr": qr.decode()}

    def clock(self) -> dict:
        lines = [x.decode("latin-1") for x in self.cmd("AI", lines=5)]
        m = re.search(r"Unixtime (\d+)", " ".join(lines))
        res = {"lines": lines}
        if m:
            res["unixtime"] = int(m[1])
            res["drift"] = int(m[1]) - round(time.time())
        return res

    def registers(self, verb: str, regs: list[int]) -> dict[int, int | str | None]:
        """RI: integers only. RL: ERR for an id that does not exist (None), other tokens as text."""
        out: dict[int, int | str | None] = {}
        for i in range(0, len(regs), BATCH):
            chunk = regs[i:i + BATCH]
            line = verb + " " + " ".join(map(str, chunk))
            (ln,) = self.cmd(line)
            toks = ln.split()
            if len(toks) != len(chunk):
                self.bad(line, ln)
            for r, t in zip(chunk, toks):
                if INT.fullmatch(t):
                    out[r] = int(t)
                elif verb == "RL" and t == b"ERR":
                    out[r] = None
                elif verb == "RL" and TOKEN.fullmatch(t):
                    out[r] = t.decode()
                else:
                    self.bad(line, ln)
        return out

    def wi(self, reg: int, value: int) -> None:
        (ln,) = self.cmd(f"WI {reg} {value}", write=True)
        if ln.strip() != b"1":
            self.bad(f"WI {reg} {value}", ln)


# ---------------------------------------------------------------- holder

class Holder:
    def __init__(self, console: Console, model: str, writable: dict[int, tuple[int, int]], log):
        self.c, self.model, self.writable, self.log = console, model, writable, log
        self.identity: dict = {}
        self.clock: dict = {}
        self.error = ""
        self.opened = utc()
        self.age = None
        self.writes = 0
        self.last_write = 0.0
        self.sent = False  # Has the current request sent WI?
        self.requests = 0
        self.stop = False

    def start(self) -> None:
        """Identify the pump right after open, then go idle. A mismatch keeps the port open in error state."""
        try:
            self.identity = self.c.ident()
            self.clock = self.c.clock()
            if not self.identity["product"].startswith(self.model):
                self.error = f"Wrong device {self.identity['product']!r}, expected {self.model}"
        except DeviceGone:
            raise
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
        finally:
            try:
                self.c.disarm()
            except DeviceGone:
                raise
            except Exception as e:  # noqa: BLE001
                self.error = self.error or f"Disarm uncertain: {e}"
        self.log("ready", identity=self.identity, error=self.error)

    def status(self) -> dict:
        return {"version": VERSION, "pid": os.getpid(), "port": self.c.port, "opened": self.opened,
                "age_at_open": self.age, "identity": self.identity, "clock": self.clock,
                "error": self.error, "failed": self.c.failed, "armed": self.c.armed,
                "writes": self.writes, "requests": self.requests}

    def _regs(self, req: dict) -> list[int]:
        regs = req.get("regs")
        if (not isinstance(regs, list) or not 1 <= len(regs) <= MAX_REQUEST
                or any(type(r) is not int or not FIRST <= r <= LAST for r in regs)):
            raise ConsoleError(f"Registers: 1–{MAX_REQUEST} integers in {FIRST}–{LAST}")
        return regs

    def handle(self, req: dict):
        op = req.get("op")
        self.requests += 1
        self.sent = False
        if op == "status":
            return self.status()
        if op == "resync":
            with self.c.session():
                ok = self.c.resync()
            return {"ok": ok}
        if self.error:
            raise ConsoleError(self.error + ". Unplug the USB cable and connect it again.")
        if self.c.failed:
            raise ConsoleError("The console is out of sync. Resync first.")
        if op == "read":
            verb = req.get("verb", "RI")
            if verb not in ("RI", "RL"):
                raise ConsoleError("The read command is RI or RL")
            regs = self._regs(req)
            t0 = time.monotonic()
            with self.c.session():
                values = self.c.registers(verb, regs)
            return {"values": {str(k): v for k, v in values.items()}, "time": utc(),
                    "ms": round((time.monotonic() - t0) * 1000)}
        if op == "ident":
            with self.c.session():
                self.identity = self.c.ident()
                self.clock = self.c.clock()
            return {"identity": self.identity, "clock": self.clock}
        if op == "write":
            return self.write(req)
        raise ConsoleError(f"Unknown request {op!r}")

    def write(self, req: dict) -> dict:
        reg, value = req.get("reg"), req.get("value")
        if type(reg) is not int or type(value) is not int:
            raise ConsoleError("Register and value must be integers")
        if reg not in self.writable:
            raise ConsoleError(f"Register {reg} is not writable")
        lo, hi = self.writable[reg]
        if not lo <= value <= hi:
            raise ConsoleError(f"Value {value} is outside {lo}…{hi}")
        if type(req.get("expect")) is not int:
            raise ConsoleError("Read the current setting before writing")
        if not self.identity.get("product", "").startswith(self.model):
            raise ConsoleError("The device has not been identified")
        if self.writes >= MAX_WRITES:
            raise ConsoleError(f"Session write limit {MAX_WRITES} reached")
        wait = WRITE_GAP - (time.monotonic() - self.last_write)
        if wait > 0:
            raise ConsoleError(f"Wait {wait:.1f} s before the next write")
        res = {"reg": reg, "value": value, "time": utc()}
        with self.c.session():
            before = self.c.registers("RI", [reg])
            res["eeprom_before"] = {str(k): v for k, v in self.c.registers("RL", list(EEPROM)).items()}
            res["before"] = before[reg]
            if req["expect"] != before[reg]:
                raise ConsoleError(f"The value has changed: {before[reg]}, the view showed {req['expect']}")
            res.update(readback=None, ok=False)
            self.last_write = time.monotonic()
            self.writes += 1
            self.sent = True
            try:
                try:
                    self.c.wi(reg, value)
                except DeviceGone:
                    raise
                except ConsoleError as e:
                    # WI is never repeated. Resync only reads, and the readback decides the result.
                    res["error"] = str(e)
                    self.c.resync()
                res["readback"] = self.c.registers("RI", [reg])[reg]
                res["ok"] = res["readback"] == value
                res["eeprom_after"] = {str(k): v for k, v in self.c.registers("RL", list(EEPROM)).items()}
            except DeviceGone:
                raise
            except ConsoleError as e:
                res.setdefault("error", str(e))
            finally:
                self.log("write", **res)
        return res


def load_writable(path: Path) -> tuple[str, dict[int, tuple[int, int]]]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for k, v in doc["registers"].items():
        if v.get("write") and v.get("min") is not None and v.get("max") is not None:
            out[int(k)] = (int(v["min"]), int(v["max"]))
    return doc["model"], out


class Log:
    def __init__(self, path: Path | None):
        self.fh = None
        if path:
            fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            self.fh = os.fdopen(fd, "a", encoding="utf-8")

    def __call__(self, kind: str, data: bytes | None = None, **extra) -> None:
        if not self.fh:
            return
        rec = {"t": utc(), "kind": kind}
        if data is not None:
            rec["ascii"] = data.decode("latin-1")
        rec.update(extra)
        self.fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.fh.flush()


def serve(holder: Holder, sock_path: Path) -> None:
    sock_path.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)
    try:
        srv.bind(str(sock_path))
    finally:
        os.umask(old)
    srv.listen(4)
    srv.settimeout(1.0)
    try:
        while not holder.stop:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                holder.c.modem()  # raises DeviceGone after unplug or pump restart
                continue
            with conn:
                conn.settimeout(10)
                data = b""
                try:
                    while not data.endswith(b"\n") and len(data) < 65536:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        data += chunk
                    req = json.loads(data)
                    if not isinstance(req, dict):
                        raise ConsoleError("The request must be a JSON object")
                    res = {"ok": True, "result": holder.handle(req)}
                except DeviceGone:
                    raise
                except Exception as e:  # noqa: BLE001
                    if holder.c.armed:
                        try:
                            holder.c.disarm()
                        except DeviceGone:
                            raise
                        except Exception as d:  # noqa: BLE001
                            holder.error = f"Disarm uncertain: {d}"
                    res = {"ok": False, "error": str(e) or type(e).__name__, "failed": holder.c.failed,
                           "sent": holder.sent}
                try:
                    conn.sendall((json.dumps(res, ensure_ascii=False) + "\n").encode())
                except OSError:
                    pass
    finally:
        srv.close()
        sock_path.unlink(missing_ok=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--socket", type=Path, required=True)
    p.add_argument("--map", type=Path, required=True)
    p.add_argument("--log-dir", type=Path, required=True)
    p.add_argument("--min-age", type=float, default=360.0)
    args = p.parse_args()

    args.log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = os.open(args.socket.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
            print(json.dumps({"error": "A session is already running"}), flush=True)
            return 3
        raise
    log = Log(args.log_dir / f"session-{datetime.now():%Y%m%d-%H%M%S}.jsonl")
    model, writable = load_writable(args.map)
    dev = find_device()
    if not dev or not dev.get("port"):
        print(json.dumps({"error": "No NIBE EMMY COM port found"}), flush=True)
        return 2
    if dev["age"] < args.min_age:
        left = args.min_age - dev["age"]
        print(json.dumps({"error": f"The device connected {dev['age']:.0f} s ago. Wait {left:.0f} s more."}),
              flush=True)
        return 4
    log("device", **dev)
    console = Console(dev["port"], log)
    holder = Holder(console, model, writable, log)
    holder.age = dev["age"]

    def term(signum, frame):
        holder.stop = True
        log("signal", signum=signum)

    signal.signal(signal.SIGTERM, term)
    signal.signal(signal.SIGINT, term)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        console.open()
    except Exception as e:  # noqa: BLE001
        log("open-failed", error=str(e))
        if console.fd is None:
            print(json.dumps({"error": f"Open failed: {e}"}), flush=True)
            return 5
        # The port is open: keep it open (closing is what wedges the device) and go idle.
        holder.error = f"Open failed: {e}"
        if not isinstance(e, SlowOpen):
            try:
                console.disarm()
            except Exception as d:  # noqa: BLE001
                log("disarm-error", error=str(d))
    subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not holder.error:
            holder.start()
        print(json.dumps({"ready": True, **holder.status()}, ensure_ascii=False), flush=True)
        serve(holder, args.socket)
    except DeviceGone as e:
        log("device-gone", error=str(e))
        console.armed = False
        return 0
    finally:
        if console.fd is not None and console.armed:
            try:
                console.disarm()
            except Exception as e:  # noqa: BLE001
                log("disarm-error", error=str(e))
        log("exit", stop=holder.stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
