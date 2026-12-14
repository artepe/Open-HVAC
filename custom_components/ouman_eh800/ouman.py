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
        if not result:
            raise RuntimeError(f"Unexpected EH-800 MEASUREMENTS response: {text!r}")
        return result

    def _property_command(self, command: str, prop_id: int) -> tuple[int, str, int, int, int]:
        last = ""
        for attempt in range(1, 4):
            text = self._command(command, 0.18, retries=1)
            last = text
            matches = list(PROP_RE.finditer(text))
            # A late reply to an earlier command can arrive in the same read; use the newest
            # reply for this property and ignore the rest.
            m = next((m for m in reversed(matches) if int(m.group(1)) == prop_id), None)
            if m:
                rmin = rmax = 0
                rm = re.match(r"\s*(\d+)\s*-\s*(\d+)\s*$", m.group(3))
                if rm:
                    rmin, rmax = int(rm.group(1)), int(rm.group(2))
                return prop_id, m.group(2), rmin, rmax, int(m.group(4))

            if matches:
                _LOGGER.warning(
                    "EH-800 replied for property %s to %r: %r",
                    int(matches[-1].group(1)),
                    command,
                    text,
                )
            else:
                _LOGGER.warning(
                    "Unexpected EH-800 property response (attempt %s/3): %r",
                    attempt,
                    text,
                )
            time.sleep(0.15)

        raise RuntimeError(f"Unexpected EH-800 response to {command!r}: {last!r}")

    def get_property(self, prop_id: int) -> tuple[int, str, int, int, int]:
        return self._property_command(f"GET PROPERTY {prop_id}", prop_id)

    def property(self, prop_id: int, value: int) -> tuple[int, str, int, int, int]:
        return self._property_command(f"SET PROPERTY {prop_id} {value}", prop_id)
