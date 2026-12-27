from __future__ import annotations
import logging
import re
import threading
import time
import serial

from ouman_usb import ACK, CAN, EOT, NAK, SOH, ConsoleError, crc16, xmodem_receive

_LOGGER = logging.getLogger(__name__)

MEASUREMENT_COUNT = 28  # MEASUREMENTS prints 28 values in a fixed order and without names.

_PORT_LOCKS: dict[str, threading.RLock] = {}
_PORT_LOCKS_GUARD = threading.Lock()

PROP_RE = re.compile(
    r"PROPERTY\(\s*(\d+)\s*\):'([^']+)'\(([^)]*)\)\s*=\s*(-?\d+)(?=\s|$)",
    re.I,
)
RANGE_RE = re.compile(r"\s*(-?\d+)\s*-\s*(-?\d+)\s*$")

# Text properties answer without a range: PROPERTY(131):'L1_NIMI' = Lattia
TEXT_RE = re.compile(r"PROPERTY\(\s*(\d+)\s*\):'([^']+)'\s*=\s*([^\r\n]*)", re.I)
# One word only: the shell keeps the first word of a text. '|' would break suomi.edt lines.
TEXT_OK = re.compile(r"^[0-9A-Za-zÅÄÖåäöÜüÉé_.,:/()+\-]{1,20}$")


def _utf8(text: str) -> str:
    """The serial stream is decoded as latin1; recover the UTF-8 text the controller stores."""
    try:
        return text.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _port_lock(port: str) -> threading.RLock:
    with _PORT_LOCKS_GUARD:
        return _PORT_LOCKS.setdefault(port, threading.RLock())


class Unconfirmed(RuntimeError):
    """A change was sent once, but what the controller now holds could not be read."""


def signed(raw: int) -> int:
    return raw - 65536 if raw >= 32768 else raw


def signed_range(low, high, *values):
    """Convert the controller's unsigned 16-bit numbers when the range has a negative minimum.

    Such a range is printed as 65496-40 (or -40-40) and its values as 65536 + value. In any
    other range a large number is a large number.
    """
    if low is not None and high is not None and (low < 0 or low > high):
        return tuple(None if v is None else signed(v) for v in (low, high, *values))
    return (low, high, *values)


def parse_property(text: str, prop_id: int) -> dict | None:
    """The newest reply for this property. A late reply to another command is skipped."""
    for m in reversed(list(PROP_RE.finditer(text))):
        if int(m.group(1)) != prop_id:
            continue
        rm = RANGE_RE.match(m.group(3))
        low, high = (int(rm.group(1)), int(rm.group(2))) if rm else (None, None)
        low, high, value = signed_range(low, high, int(m.group(4)))
        return dict(id=prop_id, name=m.group(2), min=low, max=high, value=value)
    return None


class OumanUSB:
    def __init__(self, port: str):
        self.port = port
        self.lock = _port_lock(port)

    def _command(self, command: str, wait: float = 0.18, retries: int = 3) -> str:
        last = ""
        with self.lock:
            for attempt in range(1, retries + 1):
                with serial.Serial(
                    self.port,
                    timeout=0.22,
                    write_timeout=1.0,
                    exclusive=True,
                ) as s:
                    time.sleep(0.06)
                    s.reset_input_buffer()
                    s.write((command + "\n").encode("utf-8"))
                    s.flush()
                    time.sleep(wait)

                    out = bytearray()
                    quiet_reads = 0
                    deadline = time.monotonic() + 1.8
                    while time.monotonic() < deadline:
                        chunk = s.read(4096)
                        if chunk:
                            out.extend(chunk)
                            quiet_reads = 0
                        else:
                            quiet_reads += 1
                            if out and quiet_reads >= 2:
                                break

                    last = bytes(out).decode("latin1", errors="replace")
                    if last.strip():
                        return last

                _LOGGER.warning(
                    "Empty EH-800 response for %r (attempt %s/%s)",
                    command,
                    attempt,
                    retries,
                )
                time.sleep(0.12)

        return last

    def measurements(self) -> list[tuple[float, str]]:
        """All 28 values. The reply has no names, so a list with a lost line is never returned."""
        for _ in range(3):
            text = self._command("MEASUREMENTS", 0.22, retries=1)
            result = []
            for line in text.replace("\r", "").split("\n"):
                m = re.search(r"(-?\d+(?:\.\d+)?)\s*(C|%|dig)\s*$", line.strip(), re.I)
                if m:
                    result.append((float(m.group(1)), m.group(2)))
            if len(result) == MEASUREMENT_COUNT:
                return result
            _LOGGER.warning("EH-800 sent %s of %s measurements", len(result), MEASUREMENT_COUNT)
        raise RuntimeError(
            f"Incomplete EH-800 MEASUREMENTS reply ({len(result)} of {MEASUREMENT_COUNT} values)")

    # ---- property read/write (hidden GET/SET PROPERTY interface) --------------
    def get_property(self, prop_id: int) -> dict:
        prop_id = int(prop_id)
        command = f"GET PROPERTY {prop_id}"
        text = ""
        for _ in range(3):
            text = self._command(command, 0.15, retries=1)
            reply = parse_property(text, prop_id)
            if reply:
                return reply
            time.sleep(0.15)
        raise RuntimeError(f"Unexpected EH-800 response to {command!r}: {text!r}")

    def set_property(self, prop_id: int, value: int) -> dict:
        """Send one SET and return what a separate GET then reads back.

        Every SET saves to flash and a reply can be late or damaged, so a SET is never
        repeated. The readback decides. The controller clamps a value outside its range.
        """
        prop_id, value = int(prop_id), int(value)
        with self.lock:
            problem = None
            try:
                text = self._command(f"SET PROPERTY {prop_id} {value}", 0.18, retries=1)
                if parse_property(text, prop_id) is None:
                    problem = f"unclear reply {text!r}"
            except OSError as err:
                problem = str(err)
            if problem:
                _LOGGER.warning("EH-800 SET PROPERTY %s: %s. Reading back.", prop_id, problem)
            try:
                return self.get_property(prop_id)
            except (OSError, RuntimeError) as err:
                raise Unconfirmed(
                    f"Property {prop_id}: the change was sent once and could not be read back. "
                    "Check the controller.") from err

    # ---- text properties (names shown on the display) -------------------------
    def _text_reply(self, command: str, prop_id: int, attempts: int = 3) -> dict:
        last = ""
        for attempt in range(1, attempts + 1):
            text = self._command(command, 0.15, retries=1)
            last = text
            for m in TEXT_RE.finditer(text):
                if int(m.group(1)) == prop_id:
                    return dict(id=prop_id, name=m.group(2), text=_utf8(m.group(3).rstrip()))
            time.sleep(0.15)
        raise RuntimeError(f"Unexpected EH-800 response to {command!r}: {last!r}")

    def get_text(self, prop_id: int) -> dict:
        return self._text_reply(f"GET PROPERTY {int(prop_id)}", int(prop_id))

    def set_text(self, prop_id: int, text: str) -> dict:
        if not TEXT_OK.match(text or ""):
            raise ValueError("The name must be one word (1–20 characters, no spaces or |)")
        # Sent once: every SET saves to flash, and an unclear reply is settled by reading back.
        return self._text_reply(f"SET PROPERTY {int(prop_id)} {text}", int(prop_id), attempts=1)

    # ---- device / file-system reads ------------------------------------------
    def info(self) -> dict:
        def clean(cmd):
            t = self._raw(cmd, idle=1.0, hard=5.0)
            t = t.replace("\r", "")
            # drop a trailing prompt / command echo lines
            lines = [ln for ln in t.split("\n") if ln.strip() and ln.strip() != "B:\\"]
            return "\n".join(lines).strip()
        return dict(
            osinfo=clean("OSINFO"),
            devinfo=clean("DEVINFO"),
            time=clean("TIME"),
        )

    @staticmethod
    def _drain(s, t: float = 0.5) -> None:
        end = time.monotonic() + t
        while time.monotonic() < end:
            if s.in_waiting:
                s.read(s.in_waiting)
                end = time.monotonic() + 0.2
            else:
                time.sleep(0.03)

    def _raw(self, command: str, idle: float = 1.0, hard: float = 30.0,
             retries: int = 2) -> str:
        """Send a line command and read until the B:\\ prompt returns.

        A fresh CDC-ACM session can swallow the first byte, so we send a
        harmless blank line and drain the prompt before the real command,
        and retry once if the device answers 'Unknown command' or nothing.
        """
        last = ""
        with self.lock:
            for attempt in range(retries + 1):
                with serial.Serial(self.port, timeout=0.4, write_timeout=1.0,
                                   exclusive=True) as s:
                    time.sleep(0.06)
                    s.write(b"\r\n"); time.sleep(0.2); self._drain(s, 0.4)
                    s.write((command + "\r\n").encode("ascii"))
                    s.flush()
                    out = bytearray()
                    t0 = time.monotonic(); seen = t0
                    while True:
                        n = s.in_waiting
                        if n:
                            out.extend(s.read(n)); seen = time.monotonic()
                            if out.rstrip().endswith(b"B:\\"):
                                break
                        else:
                            now = time.monotonic()
                            if now - seen > idle or now - t0 > hard:
                                break
                            time.sleep(0.03)
                last = bytes(out).decode("latin1", errors="replace")
                body = last.replace("B:\\", "").strip()
                if body and body != "Unknown command":
                    return last
                time.sleep(0.12)
        return last

    def type_file(self, name: str, hard: float = 40.0) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
            raise ValueError("Invalid file name")
        return self._raw(f"TYPE {name}", idle=1.2, hard=hard)

    def objects_ini(self) -> str:
        return self.type_file("objects.ini")

    def list_files(self) -> list[dict]:
        text = self._raw("LIST", idle=0.9, hard=15.0)
        files = []
        for line in text.replace("\r", "").split("\n"):
            m = re.match(r"\s*([\d.]+)\s+([\d:]+)\s+(\S+)\s+(\d+)\s*$", line)
            if m:
                files.append(dict(date=m.group(1), time=m.group(2),
                                  name=m.group(3), size=int(m.group(4))))
        info = ""
        mi = re.search(r"(\d+)\s*Files in drive.*?Memory usage\s*(\d+)\s*%",
                       text.replace("\n", " "))
        if mi:
            info = f"{mi.group(1)} files, memory use {mi.group(2)} %"
        return dict(files=files, summary=info)  # type: ignore[return-value]

    # ---- XModem-CRC file transfer --------------------------------------------
    def download_from_device(self, name: str, retries: int = 3) -> bytes:
        """Read a file off the EH-800 (device UPLOADs, PC receives)."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
            raise ValueError("Invalid file name")
        err = None
        for attempt in range(retries):
            try:
                return self._download_once(name)
            except RuntimeError as e:
                if "refused" in str(e):
                    raise
                err = e
                time.sleep(0.4)
        raise err  # type: ignore[misc]

    def _download_once(self, name: str) -> bytes:
        with self.lock:
            with serial.Serial(self.port, timeout=1.0, write_timeout=1.0,
                               exclusive=True) as s:
                s.write(b"\r\n"); time.sleep(0.3); self._drain(s, 0.5)
                s.write((f"UPLOAD {name}\r\n").encode("ascii")); time.sleep(0.5)
                hdr = s.read(s.in_waiting or 0)
                if b"not uploadable" in hdr:
                    raise RuntimeError(
                        "The device refused (the file cannot be read): "
                        + hdr.decode('latin1', 'replace').strip())
                if b"Error" in hdr or b"not uploaded" in hdr:
                    raise RuntimeError(
                        "Transient transfer error: "
                        + hdr.decode('latin1', 'replace').strip())
                try:
                    return xmodem_receive(s, timeout=600.0)
                except ConsoleError as e:
                    raise RuntimeError(f"{e} ({name})") from e

    def upload_to_device(self, name: str, data: bytes) -> dict:
        """Write a file onto the EH-800 (PC sends, device DOWNLOADs). WRITES FLASH.

        `acknowledged` tells whether the controller confirmed the end of the file. Read the
        file back in any case: that decides what the controller holds.
        """
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
            raise ValueError("Invalid file name")
        C = 0x43
        blocks = [data[i:i + 128] for i in range(0, len(data), 128)] or [b""]
        with self.lock:
            with serial.Serial(self.port, timeout=2.0, write_timeout=2.0,
                               exclusive=True) as s:
                s.write(b"\r\n"); time.sleep(0.3); self._drain(s, 0.5)
                s.write((f"DOWNLOAD {name}\r\n").encode("ascii")); time.sleep(0.5)
                # The receiver asks for CRC mode with a lone 'C'. A 'C' inside a message is text.
                deadline = time.monotonic() + 10
                said = bytearray()
                while True:
                    c = s.read(1)
                    said += c
                    if c and c[0] == C and not s.in_waiting:
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError("The device did not start the XModem receive. "
                                           + said.decode("latin1").strip()[:120])
                for i, blk in enumerate(blocks, start=1):
                    payload = blk + bytes([0x1A]) * (128 - len(blk))
                    crc = crc16(payload)
                    frame = bytes([SOH, i & 0xFF, 255 - (i & 0xFF)]) + payload + \
                        bytes([(crc >> 8) & 0xFF, crc & 0xFF])
                    for _try in range(6):
                        s.write(frame); s.flush()
                        r = self._answer(s)
                        if r == ACK:
                            break
                        if r == CAN:
                            raise RuntimeError("Reception cancelled (CAN)")
                    else:
                        s.write(bytes([CAN, CAN]))
                        raise RuntimeError(f"Block {i} not acknowledged (ACK)")
                acknowledged = False
                for _try in range(5):
                    s.write(bytes([EOT])); s.flush()
                    if self._answer(s) == ACK:
                        acknowledged = True
                        break
                time.sleep(0.3)
                tail = s.read(s.in_waiting or 0).decode("latin1", "replace")
        return dict(name=name, bytes=len(data), blocks=len(blocks), acknowledged=acknowledged,
                    tail=tail.strip())

    @staticmethod
    def _answer(s) -> int | None:
        """ACK, NAK or CAN, skipping repeated 'C' requests; None when nothing came in time."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            r = s.read(1)
            if not r:
                return None
            if r[0] in (ACK, NAK, CAN):
                return r[0]
        return None
