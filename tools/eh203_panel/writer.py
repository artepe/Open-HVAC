"""Guarded setting writes for the EH-203 virtual display.

The native write replaces a whole 31-byte block (command 82). Every field below was
written, read back, undone and read back on an EH-203 2.16; the L1 room setting also on 2.18.

Every write follows the bench-trial rules:
  1. Read the identity and require the controller the panel was showing.
  2. Read the block twice. Both reads must match, and the field must still hold the
     value the user saw. Otherwise refuse: something else changed it.
  3. Change only the field's bytes and send the whole block once. Never retry.
  4. Read the block back twice and report verified, not applied or mismatch.
  5. Read the identity again.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import threading
import time

from ouman_native.protocol import ProtocolError, checksum, read_request, write_ack, write_request
from ..eh203_analyze import MAP


class WriteRefused(ValueError):
    """The write was not sent. The controller is unchanged."""


@dataclass(frozen=True)
class Field:
    key: str
    id: int
    offset: int
    type: str
    scale: Decimal
    unit: str
    low: Decimal
    high: Decimal
    step: Decimal
    verified: bool = False

    @property
    def width(self):
        return 2 if self.type == "u16" else 1

    def decode(self, raw: bytes) -> Decimal:
        return int.from_bytes(raw, "big", signed=self.type.startswith("i")) * self.scale

    def encode(self, value) -> bytes:
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            raise WriteRefused("Enter a number") from None
        if not number.is_finite():
            raise WriteRefused("Enter a number")
        if not self.low <= number <= self.high:
            raise WriteRefused(f"Allowed range is {self.low} to {self.high} {self.unit}".rstrip())
        if (number - self.low) % self.step:
            raise WriteRefused(f"Use steps of {self.step} {self.unit}".rstrip())
        integer = number / self.scale
        if integer != integer.to_integral_value():
            raise WriteRefused("Value does not fit the controller's resolution")
        return int(integer).to_bytes(self.width, "big", signed=self.type.startswith("i"))

    def public(self):
        return dict(id=self.id, offset=self.offset, unit=self.unit, min=float(self.low),
                    max=float(self.high), step=float(self.step), verified=self.verified)


# key: (low, high, step, verified on hardware). Deliberately narrow, user-facing setpoints.
# Verified = written, read back twice, undone and read back on a real EH-203: all fields on
# firmware 2.16 (2026-12-18), the L1 room setpoint also on 2.18.
LIMITS = {
    "l1_room_setpoint": ("5", "35", "0.5", True),
    "l2_room_setpoint": ("5", "35", "0.5", True),
    "dhw_setpoint": ("20", "75", "0.5", True),
    "l1_night_reduction": ("0", "20", "1", True),
    "l2_night_reduction": ("0", "20", "1", True),
    "l1_supply_min": ("5", "60", "1", True),
    "l2_supply_min": ("5", "60", "1", True),
    "l1_supply_max": ("20", "95", "1", True),
    "l2_supply_max": ("20", "95", "1", True),
    "l1_parallel_shift": ("-15", "15", "1", True),
    "l2_parallel_shift": ("-15", "15", "1", True),
    **{f"{c}_curve_y{i}": ("10", "95", "1", True) for c in ("l1", "l2") for i in range(1, 6)},
}


def load_fields():
    fields = {}
    with MAP.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["key"] in LIMITS and row["key"] not in fields:
                low, high, step, verified = LIMITS[row["key"]]
                fields[row["key"]] = Field(row["key"], int(row["id"]), int(row["offset"]), row["type"],
                                           Decimal(row["scale"]), row["unit"], Decimal(low),
                                           Decimal(high), Decimal(step), verified)
    if set(fields) != set(LIMITS):
        raise RuntimeError(f"Field map lacks {sorted(set(LIMITS) - set(fields))}")
    return fields


FIELDS = load_fields()
BLOCKS = frozenset(f.id for f in FIELDS.values())


def consistent(field: Field, block: bytes):
    """Cross-checks inside the block about to be written."""
    def get(key):
        other = FIELDS[key]
        return other.decode(block[other.offset:other.offset + other.width])
    circuit = field.key[:2]
    if field.key.endswith(("supply_min", "supply_max")):
        if get(circuit + "_supply_min") >= get(circuit + "_supply_max"):
            raise WriteRefused("Minimum supply must stay below maximum supply")
    if "_curve_y" in field.key:
        # Byte 0 is the curve type. A three-point curve (1) uses points 1, 3 and 5 only.
        # Points 2 and 4 may then hold old values, so they count only when one of them is changed.
        three = block[0] == 1 and field.key[-1] in "135"
        points = [get(f"{circuit}_curve_y{i}") for i in ((1, 3, 5) if three else range(1, 6))]
        if any(a < b for a, b in zip(points, points[1:])):
            raise WriteRefused("Curve points must not rise towards warmer outdoor temperatures")


READ_TRIES = 6     # The 2.16 unit was seen to go silent for about 10 s after a write.
READ_WAIT = 2.5


def write_field(client, identity: bytes, key: str, value, expected: str, *, undo=None, sleep=time.sleep):
    """Run the guarded write. Return the journal entry. Raises WriteRefused before sending.

    Reads may be repeated after a timeout (they change nothing). The write is never repeated.
    `undo` is the journal entry to reverse. The bytes the controller held before that change go
    back as they were, also when they are outside the limits or steps for new values.
    """
    field = FIELDS.get(key)
    if field is None:
        raise WriteRefused("This setting is not writable")
    raw = bytes.fromhex(undo["old_raw"]) if undo else field.encode(value)
    retries = 0

    def read(address):
        nonlocal retries
        for attempt in range(READ_TRIES):
            try:
                return client.read(address)
            except TimeoutError:
                if attempt == READ_TRIES - 1:
                    raise
                retries += 1
                sleep(READ_WAIT)

    try:
        start = read(1)
    except TimeoutError:
        raise WriteRefused("The controller did not respond. Nothing was sent") from None
    if start != identity:
        raise WriteRefused("A different controller answered. Reload the panel")
    if identity[8] < 200:
        raise WriteRefused("Writes need firmware 2.x")
    first, second = read(field.id), read(field.id)
    if first != second:
        raise WriteRefused("The block changed between two reads. Try again later")
    span = slice(field.offset, field.offset + field.width)
    if first[span].hex(" ") != expected:
        raise WriteRefused("The controller value changed since it was displayed. Read again first")
    changed = first[:field.offset] + raw + first[span.stop:]
    if changed == first:
        raise WriteRefused("The controller already has this value")
    if not undo or changed.hex(" ") != undo["before"]:  # The original block is always allowed back.
        consistent(field, changed)
    acknowledged, error = False, None
    try:
        client.write(field.id, changed)
        acknowledged = True
    except (OSError, ProtocolError) as exc:  # Lost or refused: decide by reading back only.
        error = f"{type(exc).__name__}: {exc}"
    try:
        after = [read(field.id), read(field.id)]
        same_device = read(1) == identity
    except (OSError, ProtocolError) as exc:
        after, same_device = None, False
        error = (error + "; " if error else "") + f"readback {type(exc).__name__}: {exc}"
    if after and after[0] == after[1] == changed and same_device:
        result = "verified"
    elif after and after[0] == after[1] == first:
        result = "not_applied"
    else:
        result = "unknown" if after is None else "mismatch"
    return dict(time=datetime.now().astimezone().isoformat(timespec="seconds"), key=key,
                id=field.id, offset=field.offset, unit=field.unit,
                old=str(field.decode(first[span])), new=str(field.decode(raw)),
                old_raw=first[span].hex(" "), new_raw=raw.hex(" "), acknowledged=acknowledged,
                result=result, error=error, before=first.hex(" "),
                after=after[0].hex(" ") if after else None, verified_field=field.verified,
                read_retries=retries)


class Journal:
    """Write log with undo. Live writes also go to a JSON Lines file.

    Numbers continue from the entries already in the file, so `undo_of` names one change only.
    """

    def __init__(self, path: Path | None):
        self.path = path
        self.entries = []
        self.lock = threading.Lock()
        self.earlier = 0
        try:
            lines = path.read_text(encoding="utf-8").splitlines() if path else []
        except (OSError, UnicodeDecodeError):
            lines = []
        for line in lines:
            try:
                self.earlier = max(self.earlier, int(json.loads(line)["n"]))
            except (KeyError, TypeError, ValueError):  # A line cut short by a crash.
                continue

    def ready(self):
        """No write without a log: called before anything is sent."""
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.open("a").close()
        except OSError as err:
            raise WriteRefused(f"The change log cannot be written ({err.strerror}). Nothing was sent") from None

    def add(self, entry):
        with self.lock:
            entry = dict(entry, n=self.earlier + len(self.entries) + 1)
            self.entries.append(entry)
            if self.path:
                try:
                    with self.path.open("a", encoding="utf-8") as file:
                        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
                except OSError as err:  # The controller has been changed. Show the result, not this error.
                    entry["log_error"] = str(err)
                    print("The change log could not be written:", err, flush=True)
            return entry

    def get(self, n):
        with self.lock:
            if type(n) is not int or not self.earlier < n <= self.earlier + len(self.entries):
                raise WriteRefused("Unknown change")
            return self.entries[n - self.earlier - 1]

    def recent(self, count=20):
        with self.lock:
            return list(reversed(self.entries[-count:]))


class Simulated:
    """In-memory EH-203 for the demo. Uses the real frame codec for every request."""

    def __init__(self, blocks: dict[int, bytes]):
        self.blocks = dict(blocks)
        self.lock = threading.Lock()

    def respond(self, request: bytes) -> bytes:
        address = request[4]
        if checksum(request[1:-1]) != request[-1]:
            return bytes.fromhex("02 05 02 00 FF 06")
        if request[1] == 0x81:
            payload = self.blocks[address]
            body = bytes([6, len(payload) + 2, 0, address]) + payload
        else:
            self.blocks[address] = request[5:-1]
            body = bytes([2, 2, 0, address])
        return bytes([2]) + body + bytes([checksum(body)])

    def client(self, decoder):
        sim = self

        class Client:
            def read(self, address):
                return decoder(sim.respond(read_request(address)), address)

            def write(self, address, payload):
                if len(payload) != len(sim.blocks[address]):
                    raise ProtocolError("Wrong block size")
                return write_ack(sim.respond(write_request(address, payload)), address)

        return Client()
