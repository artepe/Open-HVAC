from __future__ import annotations
import logging
import re
import threading
import time
import serial

_LOGGER = logging.getLogger(__name__)

MEASUREMENT_COUNT = 28  # MEASUREMENTS prints 28 values in a fixed order and without names.

# property id, label, min raw, max raw, step raw, scale
PROPS = [
    (54, "L1 Supply minimum", 50, 950, 10, 10),
    (55, "L1 Supply maximum", 50, 950, 10, 10),
    (56, "L1 P band", 2, 600, 1, 1),
    (57, "L1 I time", 5, 300, 1, 1),
    (58, "L1 D time", 0, 100, 1, 1),
    (67, "L1 Curve -20C", 0, 1000, 10, 10),
    (69, "L1 Curve -10C", 0, 1000, 10, 10),
    (71, "L1 Curve 0C", 0, 1000, 10, 10),
    (73, "L1 Curve +10C", 0, 1000, 10, 10),
    (75, "L1 Curve +20C", 0, 1000, 10, 10),
    (91, "L1 Summer shutoff", 5, 95, 1, 1),
    (92, "L1 Manual valve position", 0, 100, 1, 1),
    (126, "L1 Max supply change rate", 1, 50, 1, 1),
    (127, "L1 Supply setpoint", 0, 950, 10, 10),
    (134, "L1 Fine adjustment", -40, 40, 1, 10),
]


def signed(raw: int) -> int:
    return raw - 65536 if raw >= 32768 else raw


_LIMITS = {pid: (lo, hi, step) for pid, _, lo, hi, step, _ in PROPS}

_PORT_LOCKS: dict[str, threading.RLock] = {}
_PORT_LOCKS_GUARD = threading.Lock()

PROP_RE = re.compile(
    r"PROPERTY\(\s*(\d+)\s*\):'([^']+)'\(([^)]*)\)\s*=\s*(-?\d+)(?=\s|$)",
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
            _LOGGER.debug("EH-800 sent %s of %s measurements", len(result), MEASUREMENT_COUNT)
        raise RuntimeError(
            f"Incomplete EH-800 MEASUREMENTS reply ({len(result)} of {MEASUREMENT_COUNT} values)")

    def _property_command(self, command: str, prop_id: int) -> tuple[int, str, int, int, int]:
        last = ""
        attempts = 3 if command.startswith("GET ") else 1
        for attempt in range(1, attempts + 1):
            text = self._command(command, 0.18, retries=1)
            last = text
            matches = list(PROP_RE.finditer(text))
            # A late reply to an earlier command can arrive in the same read; use the newest
            # reply for this property and ignore the rest.
            m = next((m for m in reversed(matches) if int(m.group(1)) == prop_id), None)
            if m:
                rm = re.match(r"\s*(-?\d+)\s*-\s*(-?\d+)\s*$", m.group(3))
                if not rm:
                    raise RuntimeError(f"Missing EH-800 bounds for property {prop_id}")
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
                    "Unexpected EH-800 property response (attempt %s/%s): %r",
                    attempt, attempts,
                    text,
                )
            if attempt < attempts:
                time.sleep(0.15)

        raise RuntimeError(f"Unexpected EH-800 response to {command!r}: {last!r}")

    def get_property(self, prop_id: int) -> tuple[int, str, int, int, int]:
        return self._property_command(f"GET PROPERTY {prop_id}", prop_id)

    def property(self, prop_id: int, value: int, expected: int) -> tuple[int, str, int, int, int]:
        """Change one documented property using signed, unscaled integers."""
        if type(prop_id) is not int or prop_id not in _LIMITS:
            raise ValueError("Unknown or read-only property")
        lo, hi, step = _LIMITS[prop_id]
        if type(value) is not int or not lo <= value <= hi or (value - lo) % step:
            raise ValueError("Unsupported property value or precision")
        if type(expected) is not int or not lo <= expected <= hi:
            raise ValueError("A valid previous reading is required")
        with self.lock:
            before = self.get_property(prop_id)
            if signed(before[4]) != expected:
                raise ValueError("Setting changed since the last reading")
            if not signed(before[2]) <= value <= signed(before[3]):
                raise ValueError("Value outside controller limits")
            if value == expected:
                return before
            # Never repeat a SET after a missing, late or malformed response.
            command = f"SET PROPERTY {prop_id} {value & 0xFFFF}"
            try:
                ack = self._property_command(command, prop_id)
                after = self.get_property(prop_id)
            except (OSError, RuntimeError) as err:
                raise RuntimeError("Change unconfirmed. Check the controller") from err
            if signed(ack[4]) != value or signed(after[4]) != value:
                raise RuntimeError("Change unconfirmed. Check the controller")
            return after
