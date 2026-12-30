"""Observed EH-800B 3.1.3 file formats. No device I/O."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
import struct

# Match each section at the current position. Never skip a damaged row and
# silently associate subsequent values with the wrong stored property.
SECTION = re.compile(
    r"\[([A-Za-z0-9_,]+)\]//(\d+)\nvalue=([^\n]*)\n"
    r"(?:min_value=(-?\d+)\nmax_value=(-?\d+)\n)?")
NUMERIC = {0x02, 0x06, 0x0A, 0x12, 0x16, 0x1A, 0x52, 0x5A, 0x1006, 0x105A}
TEXT = 0x1022
TEXT_IDS = {5, 13, 14, 15, 16, 18, 379}


@dataclass(frozen=True)
class Record:
    offset: int
    pid: int
    tag: int
    name: str
    value: int | None
    low: int | None
    high: int | None


def records(data: bytes, ini: bytes) -> list[Record]:
    """Cross-check two exports in file order. Do not retain text payloads."""
    text = ini.decode("latin1").replace("\r\n", "\n")
    header = "//objects.ini\n"
    if not text.startswith(header) or data[:2] != b"\x03\x00":
        raise ValueError("Unrecognised EH-800B file header")
    cursor, offset = len(header), 2
    result = []
    while cursor < len(text):
        m = SECTION.match(text, cursor)
        if not m or offset + 4 > len(data):
            raise ValueError(f"Incomplete export at record {len(result) + 1}")
        name, number, value, low, high = m.groups()
        pid, tag = struct.unpack_from("<HH", data, offset)
        if pid != int(number):
            raise ValueError(f"Different property IDs at byte {offset}")
        if tag == TEXT and pid in TEXT_IDS and low is None:
            row = Record(offset, pid, tag, name, None, None, None)
            width = 70
        elif tag in NUMERIC and pid not in TEXT_IDS and low is not None:
            if not re.fullmatch(r"-?\d+", value) or offset + 10 > len(data):
                raise ValueError(f"Invalid numeric field at byte {offset}")
            numbers = (int(value), int(low), int(high))
            if (not all(-32768 <= n <= 65535 for n in numbers)
                    or struct.unpack_from("<HHH", data, offset + 4) != tuple(n & 65535 for n in numbers)):
                raise ValueError(f"Different value or limits at byte {offset}. Take a fresh pair of exports")
            row = Record(offset, pid, tag, name, *numbers)
            width = 10
        else:
            raise ValueError(f"Unknown record layout at byte {offset}")
        result.append(row)
        offset += width
        cursor = m.end()
    if not result or offset != len(data):
        raise ValueError("Truncated or trailing data in objects.dat")
    return result


def pack_week(events: list) -> bytes:
    """Compile the observed L1_week.tpg subset. This is a local file only."""
    if type(events) is not list or not 1 <= len(events) <= 44:
        raise ValueError("Expected a non-empty list of weekly events that fits in 400 bytes")
    parts = []
    last = -1
    for event in events:
        if type(event) is not list or len(event) != 4 or any(type(n) is not int for n in event):
            raise ValueError("Expected [weekday, hour, minute, level] integers")
        day, hour, minute, level = event
        when = day * 1440 + hour * 60 + minute
        if not (0 <= day < 7 and 0 <= hour < 24 and 0 <= minute < 60 and level in (0, 2)):
            raise ValueError("Invalid day, time or level. Only observed raw levels 0 and 2 are supported")
        if when <= last:
            raise ValueError("Weekly events must be unique and in chronological order")
        last = when
        parts.append(f"{day},{hour},{minute}:{level}".encode("ascii"))
    payload = b"\n\r".join(parts)
    if len(payload) >= 400:
        raise ValueError("No room for the zero terminator in L1_week.tpg")
    return payload.ljust(400, b"\x00")


def unpack_week(data: bytes) -> list[list[int]]:
    if len(data) != 400:
        raise ValueError("Expected exactly 400 bytes of L1_week.tpg")
    events = []
    for line in data.split(b"\0", 1)[0].split(b"\n\r"):
        m = re.fullmatch(rb"(\d),(\d{1,2}),(\d{1,2}):(\d)", line)
        if not m:
            raise ValueError("Unrecognised L1 weekly event")
        events.append([int(v) for v in m.groups()])
    if pack_week(events) != data:
        raise ValueError("Non-canonical week or unknown bytes after the last event")
    return events


CHANNELS = (2, 3, 4, 5, 9, 8, 272, 306, 275)
HEADER = struct.Struct("<12H")
SAMPLE = struct.Struct("<I9h")
EPOCH = datetime(1970, 1, 1)  # wall clock stored as seconds, no local timezone conversion


def trend(data: bytes) -> list:
    """Return oldest first, retaining all nine raw channel values."""
    if len(data) < HEADER.size:
        raise ValueError("Missing trend header")
    pos, count, size, *ids = HEADER.unpack_from(data)
    if (size != SAMPLE.size or pos >= count or tuple(ids) != CHANNELS
            or len(data) != HEADER.size + size * count):
        raise ValueError("Unexpected trend channel map, ring position or size")
    result = []
    for index in range(count):
        raw = SAMPLE.unpack_from(data, HEADER.size + ((pos + index) % count) * size)
        if raw[0]:
            result.append((EPOCH + timedelta(seconds=raw[0]), raw[1:]))
    if not result:
        raise ValueError("No timestamped samples")
    return result


def compare_otr(samples, data: bytes) -> dict:
    """Match exports by unique controller-local timestamp, even if the ring advanced."""
    lines = data.decode("utf-8-sig").splitlines()
    if not lines or not lines[0].startswith("Date;Time;") or len(lines[0].rstrip(";").split(";")) != 11:
        raise ValueError("Unexpected OTR header")
    by_time = dict(samples)
    if len(by_time) != len(samples):
        raise ValueError("Ambiguous log times")
    seen = set()
    matched = 0
    for line in lines[1:]:
        cols = line.removesuffix(";").split(";")
        if len(cols) != 11:
            raise ValueError("Incomplete OTR row")
        key = datetime.strptime(" ".join(cols[:2]), "%Y-%m-%d %H:%M:%S")
        if key in seen:
            raise ValueError("Ambiguous OTR times")
        seen.add(key)
        if key not in by_time:
            continue
        for pid, raw, field in zip(CHANNELS, by_time[key], cols[2:]):
            # 272 is percent, already in whole units. No scale is inferred
            # from an all-zero or all-missing series on the other channels.
            try:
                value = Decimal(field.replace(",", "."))
                if not value.is_finite() or value != Decimal(raw) / (1 if pid == 272 and raw != -9999 else 10):
                    raise ValueError(f"Channel {pid} differs at {key}")
            except InvalidOperation as exc:
                raise ValueError("Invalid OTR number") from exc
        matched += 1
    if not matched:
        raise ValueError("No common trend timestamps")
    return {"matched": matched, "log_only": len(samples) - matched, "otr_only": len(seen) - matched}


def smallfont(data: bytes):
    """Parse EHFT 1/9/11. Return bit rows keyed by character and any unmapped tail."""
    if len(data) < 9 or data[:7] != b"EHFT\x01\x09\x0b":
        raise ValueError("Unrecognised EHFT prefix")
    count, = struct.unpack_from("<H", data, 7)
    cursor = 9 + 4 * count
    if not count or len(data) < cursor:
        raise ValueError("Incomplete glyph table")
    glyphs = {}
    for i in range(count):
        code, off = struct.unpack_from("<HH", data, 9 + i * 4)
        if off != cursor or off + 6 > len(data) or chr(code) in glyphs:
            raise ValueError("Unexpected glyph index")
        w, h = data[off:off+2]
        if not 1 <= w <= 9 or h != 11:
            raise ValueError("Unexpected glyph dimensions")
        # Bytes 2..5 of each six-byte header have unknown semantics.
        cursor = off + 6 + (w * h + 7) // 8
        if cursor > len(data):
            raise ValueError("Incomplete glyph bitmap")
        bits = "".join(f"{n:08b}" for n in data[off+6:cursor])
        glyphs[chr(code)] = [bits[y*w:(y+1)*w] for y in range(h)]
    return glyphs, data[cursor:]
