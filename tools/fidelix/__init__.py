"""Aggregate Finnish Fidelix operator lists locally. Never return free-text fields."""

import csv
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal

MODES = {"Auto": "auto", "Ohjelma": "program", "Käsi": "manual"}
ACTIVITY = {"Hälytys": True, "Normaali": False, "Normaalitila": False}
ACK = {"Kuitattu": True, "Kuittaamatta": False}
ALARM_HEADER = (
    "Asema", "Listan lukuaika (EET)", "Pistetunnus", "Säätimen selite", "Tila",
    "Ohjaustapa", "Kuittaustila", "Ryhmä", "Pisteen aikaleima", "Prioriteetti",
)
VALUE = re.compile(r"([+-]?\d+(?:[.,]\d+)?)(?:\s+(\S+))?\s+(\S+)")


def alarm_state(active, lock_state):
    """Combine a separately observed alarm flag with an IEC GetLockStateF result."""
    if type(active) is not bool or type(lock_state) is not int:
        return None
    if lock_state not in (0, 1, 2, 10, 11, 12):
        return None
    return {
        "active": active,
        "acknowledged": lock_state < 10,
        "mode": ("auto", "program", "manual")[lock_state % 10],
    }


def _rows(stream, size):
    reader = csv.reader(stream, delimiter=";", strict=True)
    for row in reader:
        if len(row) != size:
            raise ValueError("Unexpected column count")
        if reader.line_num == 1:
            row[0] = row[0].removeprefix("\ufeff")
        yield [cell.strip() for cell in row]


def _check_point(point, seen):
    if not point or point in seen:
        raise ValueError("Missing or repeated point")
    seen.add(point)


def _time(text, fmt):
    """Normalize the two explicit offsets without relying on the computer's timezone."""
    date, _, zone = text.rpartition(" ")
    offset = {"EET": "+0200", "EEST": "+0300"}.get(zone)
    if not offset:
        raise ValueError("Expected EET or EEST")
    try:
        return datetime.strptime(date + offset, fmt + "%z")
    except ValueError:
        raise ValueError("Invalid list time") from None


def read_alarms(stream):
    """One station and list time per file. Count only the rows actually provided."""
    rows = _rows(stream, len(ALARM_HEADER))
    header = next(rows, [])
    summer = ALARM_HEADER[1].replace("EET", "EEST")
    zone = "EET"
    if header and header[1] == summer:
        zone = "EEST"
        header[1] = ALARM_HEADER[1]
    if tuple(header) != ALARM_HEADER:
        raise ValueError("Unexpected alarm columns")

    seen = set()
    counts = Counter()
    snapshot = None
    for station, loaded, point, _, state, mode, ack, _, _, _ in rows:
        key = station, _time(f"{loaded} {zone}", "%d.%m.%Y %H:%M:%S")
        if not station or (snapshot is not None and snapshot != key):
            raise ValueError("Expected one station and one list time")
        snapshot = key
        _check_point(point, seen)
        if state not in ACTIVITY or ack not in ACK or mode not in MODES:
            raise ValueError("Unknown alarm state, acknowledgement or control mode")
        counts[ACTIVITY[state], ACK[ack]] += 1
    if not seen:
        raise ValueError("Empty alarm list")
    return {
        "rows": len(seen),
        "active": counts[True, True] + counts[True, False],
        "unacknowledged": counts[True, False] + counts[False, False],
        "active_acknowledged": counts[True, True],
        "active_unacknowledged": counts[True, False],
        "normal_acknowledged": counts[False, True],
        "normal_unacknowledged": counts[False, False],
    }


def _value(text):
    match = VALUE.fullmatch(text)
    if not match or match[3] not in MODES:
        raise ValueError("Expected a displayed number, optional unit and control mode")
    return Decimal(match[1].replace(",", ".")), match[2], MODES[match[3]]


def read_measurements(stream):
    """Compare two snapshots. Displayed values already include any scaling."""
    rows = _rows(stream, 4)
    header = next(rows, [])
    if not header or header[0] != "pistetunnus" or header[1] != "selite":
        raise ValueError("Expected a pair of measurement lists")
    before, after = (_time(v, "%Y-%m-%d %H:%M:%S") for v in header[2:])
    if before >= after:
        raise ValueError("Expected chronological measurement lists")

    seen = set()
    changed = modes = 0
    for point, _, first, second in rows:
        _check_point(point, seen)
        old, unit, mode = _value(first)
        new, new_unit, new_mode = _value(second)
        if unit != new_unit:
            raise ValueError("Measurement unit changed")
        changed += old != new
        modes += mode != new_mode
    if not seen:
        raise ValueError("Empty measurement list")
    return {"rows": len(seen), "values_changed": changed, "modes_changed": modes}
