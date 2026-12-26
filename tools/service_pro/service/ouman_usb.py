"""Ouman controllers on the Mac's USB: Ouflex C / Ouflex S service console (C203, S203 ...).

The console is a CDC ACM port (VID:PID 2764:1770) at 115200 8N1 with DTR on and RTS off.
Each command is one line ended with CR; answers are CRLF lines, and multi-line answers end
with OK. The Ouflex C runtime splits a command on spaces, accepts one double-quoted argument
with spaces, and handles at most 64 characters per line (decoded from the vendor's PC build
of the runtime, "Ouflex C.exe", and matched with the C203 and S203 captures of 15 Dec 2026).

Display names: an object shows PROPERTY_DESCRIPTION (28) when it is not empty, otherwise the
language text whose id is PROPERTY_DESCRIPTION_TEXTID (807). A rename therefore writes 28,
and writing an empty 28 brings the factory name back.

Only the commands matched by READ (and, for a console opened with writes enabled, WRITE) are
ever sent. Firmware, boot, format, file write, delete, key and calibration commands are
refused before a byte is written.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

OUFLEXC_VIDPID = (0x2764, 0x1770)
EH800_VIDPID = (0xEB03, 0x0920)

DESCRIPTION = 28          # PROPERTY_DESCRIPTION: user name shown on the display
DESCRIPTION_TEXTID = 807  # PROPERTY_DESCRIPTION_TEXTID: factory text id
OBJECT_NAME = 77          # PROPERTY_OBJECT_NAME: internal name, never written
MAX_LINE = 63             # bytes before CR; the runtime keeps 64 including the terminator
MAX_NAME = 20             # characters; the controller's own rename editor is about this wide
NAME_CHARS = re.compile(r"^[^\"#{}\x00-\x1f\x7f-\x9f]*$")

READ = [
    re.compile(r"GETVALUE(STRUCT)? \d{1,5} \d{1,5}"),
    re.compile(r"FIRMWARE"),
    re.compile(r"READHWVER"),
    re.compile(r"DIR A:"),
    re.compile(r"UPLOAD [A-Za-z0-9_\-]{1,40}\.bmp"),
]
WRITE = [
    re.compile(r'SETVALUE \d{1,5} 28 "[^"\r\n#{}]{0,20}"'),
]
ANSWER = re.compile(r"^(\d+) (\d+):(\d+)#(-?\d+)#(.*)$")
TEXT = re.compile(r"^\{(\d+)#(\d+)#(.*)\}#?$", re.S)

SOH, STX, EOT, ACK, NAK, CAN = 0x01, 0x02, 0x04, 0x06, 0x15, 0x18


class ConsoleError(Exception):
    pass


def usb_devices():
    """Every Ouman USB service port on this Mac (call-up devices only)."""
    try:
        from serial.tools import list_ports
    except ImportError:  # pyserial missing: nothing can be opened anyway
        return []
    out = []
    for p in list_ports.comports():
        if not p.device.startswith("/dev/cu."):
            continue
        kind = {OUFLEXC_VIDPID: "ouflexc", EH800_VIDPID: "eh800"}.get((p.vid, p.pid))
        if kind:
            out.append(dict(device=p.device, kind=kind, product=p.product or "",
                            manufacturer=p.manufacturer or ""))
    return sorted(out, key=lambda d: d["device"])


def allowed(line, write=False):
    return any(r.fullmatch(line) for r in READ) or (write and any(r.fullmatch(line) for r in WRITE))


def parse_struct(text):
    """'459 85:8#0#4.000#' or '1 28:10#0#{8#8#S203 16M}' -> dict, None for ERROR."""
    m = ANSWER.match(text.strip())
    if not m:
        return None
    obj, prop, typ, flag, payload = int(m[1]), int(m[2]), int(m[3]), int(m[4]), m[5]
    out = dict(object=obj, property=prop, type=typ, flag=flag, raw=payload)
    t = TEXT.match(payload)
    if t:
        size, length, body = int(t[1]), int(t[2]), t[3]
        out.update(text=body[:length] if length <= len(body) else body, size=size, length=length)
        out["value"] = out["text"]
        return out
    value = payload.rstrip("#")
    out["value"] = value
    try:
        out["number"] = float(value)
    except ValueError:
        pass
    return out


def check_name(text):
    """Validate a display name for the 203 family. Returns the cp1252 bytes."""
    if not isinstance(text, str):
        raise ValueError("The name must be text")
    if text != text.strip():
        raise ValueError("Remove spaces at the start and end of the name")
    if len(text) > MAX_NAME:
        raise ValueError(f"The name is too long (at most {MAX_NAME} characters)")
    if not NAME_CHARS.match(text):
        raise ValueError("The name cannot contain \" # { }")
    try:
        return text.encode("cp1252")
    except UnicodeEncodeError:
        raise ValueError("The name has a character the controller cannot display")


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


class OuflexConsole:
    """One open session on an Ouflex C / Ouflex S Mini USB console."""

    def __init__(self, port, write=False, log=None, gap=0.03):
        self.port, self.write_enabled, self.log, self.gap = port, write, log, gap

    # ---- session ------------------------------------------------------------
    @classmethod
    def open(cls, device=None, write=False, log=None):
        import serial
        devices = [d["device"] for d in usb_devices() if d["kind"] == "ouflexc"]
        if device:
            if device not in devices:
                raise ConsoleError("The selected C203/S203 USB port was not found")
            devices = [device]
        if not devices:
            raise ConsoleError("No C203/S203 controller found on USB (2764:1770). Connect the Mini-USB cable.")
        if len(devices) > 1:
            raise ConsoleError("Several Ouman USB controllers are connected. Choose a port.")
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout = devices[0], 115200, 0.05, 2
        s.exclusive = True
        s.dtr, s.rts = True, False
        try:
            s.open()
        except (OSError, serial.SerialException) as exc:
            raise ConsoleError("The USB port is busy. Close other programs using the controller. (%s)" % exc)
        time.sleep(0.3)
        s.reset_input_buffer()
        return cls(s, write=write, log=log)

    def close(self):
        try:
            self.port.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _emit(self, **kw):
        if self.log is not None:
            kw = {"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **kw}
            self.log.write(json.dumps(kw, ensure_ascii=False) + "\n")
            self.log.flush()

    # ---- commands ------------------------------------------------------------
    def _send(self, line):
        if not allowed(line, self.write_enabled):
            raise PermissionError("Command blocked: %r" % line)
        data = line.encode("cp1252")
        if len(data) > MAX_LINE:
            raise ValueError("The command is too long for the controller (%d characters)" % len(data))
        self.port.reset_input_buffer()
        self.port.write(data + b"\r")
        self._emit(event="tx", cmd=line)

    def cmd(self, line, timeout=3.0):
        """Send one command and return its first answer line."""
        self._send(line)
        t, got = time.monotonic(), b""
        while time.monotonic() - t < timeout and b"\n" not in got:
            got += self.port.read(4096)
        text = got.split(b"\n", 1)[0].decode("cp1252", "replace").strip()
        self._emit(event="rx", cmd=line, text=text)
        time.sleep(self.gap)
        if not got:
            raise ConsoleError("The controller did not answer the command %s" % line.split(" ", 1)[0])
        return text

    def lines(self, line, timeout=10.0):
        """Send a command whose answer is several lines ending with OK or ERROR."""
        self._send(line)
        t, got = time.monotonic(), b""
        while time.monotonic() - t < timeout:
            got += self.port.read(4096)
            tail = got.rstrip(b"\r\n").rsplit(b"\n", 1)[-1].strip()
            if tail in (b"OK", b"ERROR"):
                break
        text = got.decode("cp1252", "replace")
        self._emit(event="rx", cmd=line, text=text[-2000:])
        time.sleep(self.gap)
        rows = [r.rstrip("\r") for r in text.split("\n") if r.strip()]
        if not rows or rows[-1].strip() != "OK":
            raise ConsoleError("The controller did not confirm the command %s" % line.split(" ", 1)[0])
        return rows[:-1]

    def get(self, obj, prop):
        v = parse_struct(self.cmd("GETVALUESTRUCT %d %d" % (obj, prop)))
        if v is not None and (v["object"], v["property"]) != (obj, prop):
            raise ConsoleError("The reply belonged to another point (%d/%d)" % (v["object"], v["property"]))
        return v

    def getvalue(self, obj, prop):
        text = self.cmd("GETVALUE %d %d" % (obj, prop))
        return None if text == "ERROR" else text

    def identify(self):
        kind = self.getvalue(1, 31)
        if kind != "OuflexC":
            raise ConsoleError("The device did not answer like an Ouflex C controller (%r)" % kind)
        out = dict(kind=kind, model=self.getvalue(1, 28) or "", platform=self.getvalue(1, 70) or "",
                   app=self.getvalue(1, 12) or "", platform_version=self.getvalue(1, 630) or "")
        out["firmware"] = self.cmd("FIRMWARE")
        out["hardware"] = self.cmd("READHWVER")
        return out

    # ---- names --------------------------------------------------------------
    def name(self, obj):
        v = self.get(obj, DESCRIPTION)
        if v is None or v["type"] != 10:
            return None
        return v["text"]

    def set_name(self, obj, text):
        """Write one display name (property 28). Returns the readback."""
        check_name(text)
        answer = self.cmd('SETVALUE %d 28 "%s"' % (obj, text))
        if answer != "OK":
            raise ConsoleError("The controller rejected the name (%s)" % answer)
        return self.name(obj)

    # ---- files (read-only) -----------------------------------------------------
    def dir(self):
        files = []
        for row in self.lines("DIR A:"):
            m = re.match(r"^(\S(?:.*\S)?)\s{2,}([\d.]+)\s*$", row)
            if m and not row.startswith(" "):
                files.append(dict(name=m[1], size=int(m[2].replace(".", ""))))
        return files

    def upload(self, name, size=None, timeout=60.0):
        """Read one image file from flash with XModem (controller -> Mac)."""
        self._send("UPLOAD %s" % name)
        data = xmodem_receive(self.port, timeout=timeout)
        # the console prints its status line after the transfer
        time.sleep(0.3)
        tail = self.port.read(4096).decode("cp1252", "replace").strip()
        self._emit(event="rx", cmd="UPLOAD", bytes=len(data), tail=tail[-200:])
        if size is not None:
            if len(data) < size:
                raise ConsoleError("The file is incomplete (%d/%d bytes)" % (len(data), size))
            data = data[:size]
        return data


def xmodem_receive(port, timeout=60.0, idle=10.0):
    """XModem-CRC receiver with a checksum fallback. Returns the payload with padding kept.

    Gives up when no block arrives for `idle` seconds, or after `timeout` seconds in total.
    """
    deadline = time.monotonic() + timeout
    heard = time.monotonic()
    crc_mode, out, expect = True, bytearray(), 1
    first = time.monotonic() + 0.75
    asked = 0
    started = False
    while time.monotonic() < deadline:
        if not started:
            if time.monotonic() >= first:
                if asked >= 3:
                    crc_mode = False
                port.write(b"C" if crc_mode else bytes([NAK]))
                asked += 1
                first = time.monotonic() + 1.0
                if asked > 8:
                    raise ConsoleError("The XModem transfer did not start")
        head = port.read(1)
        if not head:
            if started and time.monotonic() - heard > idle:
                break
            continue
        h = head[0]
        if h == EOT:
            port.write(bytes([ACK]))
            return bytes(out)
        if h == CAN:
            raise ConsoleError("The controller aborted the transfer")
        if h not in (SOH, STX):
            continue
        started = True
        size = 128 if h == SOH else 1024
        need = 2 + size + (2 if crc_mode else 1)
        block = bytearray()
        t = time.monotonic()
        while len(block) < need and time.monotonic() - t < 5:
            block += port.read(need - len(block))
        if len(block) < need or block[0] != (255 - block[1]):
            port.write(bytes([NAK]))
            continue
        payload = bytes(block[2:2 + size])
        if crc_mode:
            ok = crc16(payload) == (block[-2] << 8 | block[-1])
        else:
            ok = sum(payload) & 0xFF == block[-1]
        if not ok:
            port.write(bytes([NAK]))
            continue
        number = block[0]
        if number == (expect - 1) & 0xFF:  # repeated block after a lost ACK
            port.write(bytes([ACK]))
            continue
        if number != expect & 0xFF:
            port.write(bytes([CAN, CAN]))
            raise ConsoleError("The XModem blocks arrived out of order")
        out += payload
        expect += 1
        heard = time.monotonic()
        port.write(bytes([ACK]))
        if len(out) > 4 * 1024 * 1024:
            port.write(bytes([CAN, CAN]))
            raise ConsoleError("The file is too large")
    port.write(bytes([CAN, CAN]))
    raise ConsoleError("The XModem transfer stopped")
