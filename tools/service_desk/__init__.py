"""Offline adapters. Only fixed labels, numeric values and relative times reach the viewer."""
from __future__ import annotations

from collections import deque
import csv
from datetime import datetime
import json
import math
import re

from tools.daikin.profile import ALARMS, active_alarms
from tools.fidelix import read_alarms, read_measurements
from tools.thermia.points import Point, VERSIONS, alarm_inputs, inventory


def device(profile, model, points):
    if not points:
        raise ValueError("No observations")
    return dict(id=profile, profile=profile, title=model, model=model, points=points,
                state="saved", history=[], access="monitor")


def fidelix(alarms=None, measurements=None):
    points = []
    if alarms is not None:
        a = read_alarms(alarms)
        if not a["rows"]:
            raise ValueError("Empty alarm list")
        points.extend([
            dict(key="alarms", name="Alarm rows", value=a["rows"]),
            dict(key="active", name="Active alarms", value=a["active"], alert=a["active"] > 0),
            dict(key="ack", name="Pending acknowledgements", value=a["unacknowledged"],
                 pending=a["unacknowledged"] > 0),
            dict(key="normal", name="Normal but awaiting acknowledgement", value=a["normal_unacknowledged"]),
            dict(key="both", name="Active and acknowledged", value=a["active_acknowledged"]),
        ])
    if measurements is not None:
        m = read_measurements(measurements)
        if not m["rows"]:
            raise ValueError("Empty measurement list")
        points.extend([
            dict(key="points", name="Compared measurements", value=m["rows"]),
            dict(key="values", name="Values changed", value=m["values_changed"]),
            dict(key="modes", name="Control modes changed", value=m["modes_changed"]),
        ])
    return device("fidelix", "Fidelix FX-3000-C · List totals", points)


def scan(stream):
    """Use the bundled Genesis map, never user-supplied names, units or scaling."""
    doc = json.load(stream)
    version = doc["map"]
    if version not in VERSIONS or not doc["readings"]:
        raise ValueError("Expected a Thermia scan with a known register map")
    registers = {(p["fc"], p["address"]): p for p in inventory(version)}
    values = {}
    for item in doc["readings"]:
        key = fc, address = item["fc"], item["address"]
        if (type(fc) is not int or type(address) is not int or key not in registers or key in values):
            raise ValueError("Unexpected or duplicate Thermia register")
        row = registers[key]
        value = None
        if item["status"] == "ok":
            if not re.fullmatch(r"[a-fA-F0-9]{4}", item["raw"]):
                raise ValueError("Expected one Thermia word")
            kind = "u16" if row["word"] or fc < 3 else "s16"
            value = Point(fc, address, row["name"], kind, row["divisor"]).decode([int(item["raw"], 16)])
            if type(item["value"]) not in (int, float) or value != item["value"]:
                raise ValueError("Thermia value does not match the saved word")
        values[key] = value
    return version, values, registers


def thermia(before, after):
    version, start, registers = scan(before)
    other, end, _ = scan(after)
    if other != version or start.keys() != end.keys():
        raise ValueError("Use scans of the same map and register selection")
    alarms = {(p.fc, p.address) for p in alarm_inputs(version)}
    points = []
    for key, value in end.items():
        row = registers[key]
        label = f"FC{key[0]:02}/{key[1]}"
        points.append(dict(key=label, name=f"{row['name']} · {label}", unit=row["unit"],
                           value=value, before=start[key], alert=key in alarms and bool(value),
                           beforeAlert=key in alarms and bool(start[key])))
    return device("thermia", f"Thermia Mega · Genesis {version}", points)


DAIKIN_POINTS = {
    "inlet_C": ("Water inlet", "°C"), "outlet_C": ("Water outlet", "°C"),
    "target_C": ("Target", "°C"), "outdoor_C": ("Outdoor air", "°C"),
    "capacity_pct": ("Capacity", "%"), "capacity_limit_pct": ("Capacity limit", "%"),
    "status": ("Unit status", None), "mode": ("Mode", None), "defrost": ("Defrost", None),
    "pump_request": ("Pump request", None), "c1_state": ("Circuit 1 state", None),
    "c2_state": ("Circuit 2 state", None), "c1_capacity_pct": ("Circuit 1 capacity", "%"),
    "c2_capacity_pct": ("Circuit 2 capacity", "%"),
}


def daikin(stream):
    """Use complete scans. Keep first, last and 180 recent samples, even for long recordings."""
    rows = csv.DictReader(stream, strict=True)
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames):
        raise ValueError("Invalid Daikin headers")
    first = previous = source = None
    samples = deque(maxlen=180)
    seen = set()
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("Incomplete recording")
        start, end = (datetime.fromisoformat(row[k]) for k in ("start_utc", "end_utc"))
        if (not start.tzinfo or not end.tzinfo or start > end
                or row["baseline"] != ("1" if first is None else "0")
                or (first and (source != row["source"] or start < previous))):
            raise ValueError("Use a single ordered recording")
        previous = end
        words = {address: int(row[f"raw_{address}"]) for address in ALARMS}
        if not all(0 <= word <= 65535 for word in words.values()):
            raise ValueError("Invalid alarm word")
        active = active_alarms(words)
        seen.update(active)
        values = {k: float(row[k]) for k in DAIKIN_POINTS}
        if not all(math.isfinite(v) and abs(v) <= 65535 for v in values.values()):
            raise ValueError("Invalid Daikin reading")
        if first is None:
            first, initial, source, origin = values, active, row["source"], end
        samples.append((round((end - origin).total_seconds() * 1000), values))
    if first is None:
        raise ValueError("No complete Daikin scans")
    points = [dict(key=k, name=name, unit=unit, value=values[k], before=first[k],
                   samples=[dict(t=t, v=sample[k]) for t, sample in samples])
              for k, (name, unit) in DAIKIN_POINTS.items()]
    for label in sorted(seen):
        points.append(dict(key=label, name=label + " · Seen in recording", before=label in initial,
                           value=label in active, alert=label in active, beforeAlert=label in initial))
    title = "Demo recording" if source == "demo" else "Recorded scans"
    return device("daikin", f"Daikin EWYE-CZ · {title}", points)
