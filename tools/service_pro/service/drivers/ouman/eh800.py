from __future__ import annotations
import logging
import re
import threading
import time
import serial

_LOGGER = logging.getLogger(__name__)

_PORT_LOCKS: dict[str, threading.RLock] = {}
_PORT_LOCKS_GUARD = threading.Lock()

PROP_RE = re.compile(
    r"PROPERTY\(\s*(\d+)\s*\):'([^']+)'\(([^)]*)\)\s*=\s*(-?\d+)",
    re.I,
)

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
        text = self._command("MEASUREMENTS", 0.22)
        result = []
        for line in text.replace("\r", "").split("\n"):
            m = re.search(r"(-?\d+(?:\.\d+)?)\s*(C|%|dig)\s*$", line.strip(), re.I)
            if m:
                result.append((float(m.group(1)), m.group(2)))
        if not result:
            raise RuntimeError(f"Unexpected EH-800 MEASUREMENTS response: {text!r}")
        return result

    def property(self, prop_id: int, value: int) -> tuple[int, str, int, int, int]:
        command = f"SET PROPERTY {prop_id} {value}"
        last = ""

        for attempt in range(1, 4):
            text = self._command(command, 0.18, retries=1)
            last = text
            m = PROP_RE.search(text)
            if m:
                returned_id = int(m.group(1))
                name = m.group(2)
                range_text = m.group(3).strip()
                returned_value = int(m.group(4))
                rmin = rmax = 0
                rm = re.match(r"\s*(\d+)\s*-\s*(\d+)\s*$", range_text)
                if rm:
                    rmin, rmax = int(rm.group(1)), int(rm.group(2))

                if returned_id != prop_id:
                    _LOGGER.warning(
                        "EH-800 replied for property %s while writing %s: %r",
                        returned_id,
                        prop_id,
                        text,
                    )
                    time.sleep(0.12)
                    continue

                return returned_id, name, rmin, rmax, returned_value

            _LOGGER.warning(
                "Unexpected EH-800 property response (attempt %s/3): %r",
                attempt,
                text,
            )
            time.sleep(0.15)

        raise RuntimeError(f"Unexpected EH-800 response to {command!r}: {last!r}")

    # ---- property read/write (hidden GET/SET PROPERTY interface) --------------
    def get_property(self, prop_id: int) -> dict:
        text = self._command(f"GET PROPERTY {int(prop_id)}", 0.15, retries=3)
        m = PROP_RE.search(text)
        if not m:
            raise RuntimeError(
                f"Unexpected EH-800 response to GET PROPERTY {prop_id}: {text!r}")
        rmin = rmax = None
        rm = re.match(r"\s*(-?\d+)\s*-\s*(-?\d+)\s*$", m.group(3).strip())
        if rm:
            rmin, rmax = int(rm.group(1)), int(rm.group(2))
        return dict(id=int(m.group(1)), name=m.group(2),
                    min=rmin, max=rmax, value=int(m.group(4)))

    def set_property(self, prop_id: int, value: int) -> dict:
        rid, name, rmin, rmax, val = self.property(int(prop_id), int(value))
        return dict(id=rid, name=name, min=rmin, max=rmax, value=val)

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
            raise ValueError("Nimen pitää olla yksi sana (1–20 merkkiä, ei välilyöntejä eikä |-merkkiä)")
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
            raise ValueError("Virheellinen tiedostonimi")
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
            info = f"{mi.group(1)} tiedostoa, muistin käyttö {mi.group(2)} %"
        return dict(files=files, summary=info)  # type: ignore[return-value]

    # ---- XModem-CRC file transfer --------------------------------------------
    @staticmethod
    def _crc16(data: bytes) -> int:
        c = 0
        for x in data:
            c ^= x << 8
            for _ in range(8):
                c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        return c

    def download_from_device(self, name: str, retries: int = 3) -> bytes:
        """Read a file off the EH-800 (device UPLOADs, PC receives)."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
            raise ValueError("Virheellinen tiedostonimi")
        err = None
        for attempt in range(retries):
            try:
                return self._download_once(name)
            except RuntimeError as e:
                if "kieltäytyi" in str(e):
                    raise
                err = e
                time.sleep(0.4)
        raise err  # type: ignore[misc]

    def _download_once(self, name: str) -> bytes:
        SOH, STX, EOT, ACK, NAK, CAN, C = 1, 2, 4, 6, 0x15, 0x18, 0x43
        with self.lock:
            with serial.Serial(self.port, timeout=1.0, write_timeout=1.0,
                               exclusive=True) as s:
                s.write(b"\r\n"); time.sleep(0.3); self._drain(s, 0.5)
                s.write((f"UPLOAD {name}\r\n").encode("ascii")); time.sleep(0.5)
                hdr = s.read(s.in_waiting or 0)
                if b"not uploadable" in hdr:
                    raise RuntimeError(
                        "Laite kieltäytyi (tiedostoa ei voi lukea): "
                        + hdr.decode('latin1', 'replace').strip())
                if b"Error" in hdr or b"not uploaded" in hdr:
                    raise RuntimeError(
                        "Ohimenevä siirtovirhe: "
                        + hdr.decode('latin1', 'replace').strip())
                started = False
                for _ in range(15):
                    s.write(bytes([C])); time.sleep(0.25)
                    if s.in_waiting:
                        started = True; break
                if not started:
                    raise RuntimeError(f"Ei XModem-vastausta: {hdr!r}")
                data = bytearray()
                while True:
                    c = s.read(1)
                    if not c:
                        s.write(bytes([C])); continue
                    b0 = c[0]
                    if b0 == EOT:
                        s.write(bytes([ACK])); break
                    if b0 == CAN:
                        raise RuntimeError("Siirto peruttu (CAN)")
                    if b0 in (SOH, STX):
                        n = 128 if b0 == SOH else 1024
                        rest = s.read(2 + n + 2)
                        if len(rest) < 2 + n + 2:
                            s.write(bytes([NAK])); continue
                        bn, bnc = rest[0], rest[1]
                        payload = rest[2:2 + n]
                        rc = (rest[2 + n] << 8) | rest[2 + n + 1]
                        if bn != (255 - bnc) or self._crc16(payload) != rc:
                            s.write(bytes([NAK])); continue
                        data += payload
                        s.write(bytes([ACK]))
        return bytes(data)

    def upload_to_device(self, name: str, data: bytes) -> dict:
        """Write a file onto the EH-800 (PC sends, device DOWNLOADs). WRITES FLASH."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name or ""):
            raise ValueError("Virheellinen tiedostonimi")
        SOH, EOT, ACK, NAK, CAN, C = 1, 4, 6, 0x15, 0x18, 0x43
        blocks = [data[i:i + 128] for i in range(0, len(data), 128)] or [b""]
        with self.lock:
            with serial.Serial(self.port, timeout=2.0, write_timeout=2.0,
                               exclusive=True) as s:
                s.write(b"\r\n"); time.sleep(0.3); self._drain(s, 0.5)
                s.write((f"DOWNLOAD {name}\r\n").encode("ascii")); time.sleep(0.5)
                # wait for receiver to request CRC mode ('C')
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    c = s.read(1)
                    if c and c[0] == C:
                        break
                    if c and c[0] == NAK:
                        break
                else:
                    raise RuntimeError("Laite ei aloittanut XModem-vastaanottoa")
                for i, blk in enumerate(blocks, start=1):
                    payload = blk + bytes([0x1A]) * (128 - len(blk))
                    crc = self._crc16(payload)
                    frame = bytes([SOH, i & 0xFF, 255 - (i & 0xFF)]) + payload + \
                        bytes([(crc >> 8) & 0xFF, crc & 0xFF])
                    for _try in range(6):
                        s.write(frame); s.flush()
                        r = s.read(1)
                        if r and r[0] == ACK:
                            break
                        if r and r[0] == CAN:
                            raise RuntimeError("Vastaanotto peruttu (CAN)")
                    else:
                        raise RuntimeError(f"Lohko {i} ei kuitattu (ACK)")
                s.write(bytes([EOT]))
                s.read(1)  # ACK for EOT
                time.sleep(0.3)
                tail = s.read(s.in_waiting or 0).decode("latin1", "replace")
        return dict(name=name, bytes=len(data), blocks=len(blocks), tail=tail.strip())
