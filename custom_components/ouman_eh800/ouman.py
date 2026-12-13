from __future__ import annotations
import hashlib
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

def _port_lock(port: str) -> threading.RLock:
    with _PORT_LOCKS_GUARD:
        return _PORT_LOCKS.setdefault(port, threading.RLock())

class OumanUSB:
    def __init__(self, port: str):
        self.port = port
        # Stable for the configured serial path; use /dev/serial/by-id where available.
        self.device_key = hashlib.sha256(port.encode('utf-8')).hexdigest()[:24]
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
                    s.write((command + "\n").encode("ascii"))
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
        # The legacy channel mapping is positional. Never publish a short or
        # overlong frame as valid data: missing rows would shift later sensors.
        if len(result) != 28:
            raise RuntimeError(f"Incomplete EH-800 MEASUREMENTS frame: {len(result)}/28 rows")
        return result

    def property(self, prop_id: int, value: int) -> tuple[int, str, int, int, int]:
        command = f"SET PROPERTY {prop_id} {value}"
        # A timeout may happen after a successful write. Never resend blindly.
        text = self._command(command, 0.18, retries=1)
        matches = list(PROP_RE.finditer(text))
        if len(matches) != 1:
            raise RuntimeError("EH-800 write outcome unknown; inspect controller before retrying")
        m = matches[0]
        returned_id, returned_value = int(m.group(1)), int(m.group(4))
        if returned_id != prop_id or (returned_value & 0xFFFF) != (value & 0xFFFF):
            raise RuntimeError("EH-800 write acknowledgement mismatch; inspect controller")
        rmin = rmax = 0
        rm = re.fullmatch(r"\s*(-?\d+)\s*-\s*(-?\d+)\s*", m.group(3))
        if rm:
            rmin, rmax = int(rm.group(1)), int(rm.group(2))
        return returned_id, m.group(2), rmin, rmax, returned_value
