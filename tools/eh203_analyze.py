"""Decode and compare private full EH-203 2.18 captures without opening any port."""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from ouman_native.eh203 import decode, identify
from ouman_native.profile import controller_time
from ouman_native.protocol import ProtocolError
from .eh203_capture import IDS, SETTINGS, blocks, replay

MAP = Path(__file__).parents[1] / "docs/ouman/eh203/fields.csv"
LABELS = {
    1: "Identity", 2: "Clock", 3: "Clock format", 4: "Heating times A",
    5: "Heating events A", 6: "Heating times B", 7: "Heating events B",
    8: "Relay times", 9: "Relay events", 10: "Relay times, second block",
    11: "Relay events, second block", 12: "L1 settings", 13: "Room targets and tuning",
    14: "L2 settings", 15: "Supply calculation", 16: "DHW settings", 17: "Input routing",
    18: "Outdoor", 19: "Outdoor from the serial line", 20: "L1 supply", 21: "L1 room",
    22: "L1 room from the serial line", 23: "L1 return", 24: "DHW supply",
    25: "DHW circulation", 26: "L2 supply", 27: "T6, route dependent",
    28: "L2 room from the serial line",
    33: "Input 9", 34: "Input 10", 36: "Clock-shaped tail", 38: "Clock-shaped tail",
    40: "Weekday", 41: "Input 11", 42: "Operating modes", 43: "Digital input roles",
    44: "Relay and meter settings", 45: "Digital inputs and relay bits",
    47: "Pressure and pump settings", 49: "L1 actuator", 50: "L2 actuator",
    51: "DHW actuator", 58: "Relay 1 override", 59: "Relay 2 override",
    60: "Peak power (Trend)", 61: "Peak flow (Trend)", 63: "Heat energy (Trend)",
    64: "District water (Trend)", 65: "L1 curve", 66: "L2 curve",
}


def size(address):
    if address in (2, 3):
        return 7
    if address in (35, 37, 39):
        return 6
    if address in (36, 38, 60, 61, 63, 64):
        return 13
    if address in (40, 49, 50, 51, 52, 55, 96, 97):
        return 1
    if address in (58, 59):
        return 4
    if address in (98, 99):
        return 182
    if 18 <= address <= 34 or address in (41, 42, 43, 45, 53, 54, 56, 57):
        return 2
    return 31


def validate(data):
    if set(data) != set(IDS) or any(len(data[k]) != size(k) for k in IDS):
        raise ProtocolError("Incomplete or different layout, expected all 71 EH-203 data blocks")
    if data[1][4:9] != b"203\0\xda":
        raise ProtocolError("Expected the EH-203 2.18 layout")


def settings(data, *, skip_missing=False):
    """External field definitions. 'source' identifies the map, not local validation."""
    with MAP.open(encoding="utf-8") as file:
        for field in csv.DictReader(file):
            addr, offset = int(field["id"]), int(field["offset"])
            if skip_missing and addr not in data:
                continue
            width = {"u8": 1, "i8": 1, "u16": 2}[field["type"]]
            raw = data[addr][offset:offset+width]
            if len(raw) != width:
                raise ProtocolError(f"Incomplete field {field['key']}")
            integer = int.from_bytes(raw, "big", signed=field["type"].startswith("i"))
            yield dict(field, raw=raw.hex(" "), value=str(integer * Decimal(field["scale"])))


def schedule(data):
    """Decode only established block pairs. Empty masks do not imply deleted times."""
    names = ("L1 reduction", "L2 reduction", "DHW boost", "Relay 1", "Relay 2")

    def event(address, idx):
        times, events = data[address], data[address+1]
        return int.from_bytes(times[1+2*idx:3+2*idx], "big"), events[idx], events[idx+14]

    for address in (4, 6, 8, 10):
        if address == 10 and not {10, 11} <= data.keys():
            continue
        if len(data[address]) != 31 or len(data[address+1]) != 31:
            raise ProtocolError("Expected a complete schedule pair")
        for idx in range(14):
            minute, mask, code = event(address, idx)
            if not (minute or mask or code):
                continue
            # 2.16 returns relay events 1-4 a second time in slots 7-10 of IDs 10 and 11.
            if address == 10 and 6 <= idx < 10 and event(10, idx) == event(8, idx-6):
                continue
            action, channel = divmod(code, 16)
            allowed = (3, 4) if address >= 8 else (0, 1, 2)
            valid = minute < 1440 and mask <= 127 and action in (1, 2) and channel in allowed
            yield {"pair": [address, address+1], "slot": idx, "minute": minute,
                   "weekday_mask": mask, "code": code,
                   "time": f"{minute//60:02d}:{minute%60:02d}" if valid else None,
                   "days": [day for i, day in enumerate("Mon Tue Wed Thu Fri Sat Sun".split())
                            if mask & (1 << i)] if valid else None,
                   "name": names[channel] if valid else None,
                   "action": ("on" if action == 1 else "off") if valid else None}


def roles(data):
    result = {}
    for key, address in (("mode", 42), ("input", 43)):
        a, b = data[address]
        result[key + "_codes"] = [b & 15, b >> 4, a & 15]
    for k in (58, 59):
        word = int.from_bytes(data[k][2:], "big")
        result[f"relay_{k-57}"] = {"override_code": word >> 12, "minutes": word & 4095}
    return result


def compare(first, other):
    validate(first)
    validate(other)
    if first[1] != other[1]:
        raise ProtocolError("Refusing to compare different identities")
    return {k: [offset for offset, (a, b) in enumerate(zip(first[k], other[k])) if a != b]
            for k in IDS if first[k] != other[k]}


def csv_file(path, rows):
    rows = list(rows)
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def export(paths, dest):
    samples = [blocks(p) for p in paths]
    origin = samples[0]
    validate(origin)
    differences = [compare(origin, sample) for sample in samples]
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    overview, packet_rows = [], []
    for path, data, changes in zip(paths, samples, differences):
        records = replay(path)
        for record in records:
            tx, rx = record["tx"], record["rx"]
            packet_rows.append(dict(file=path.name, utc=record["time"], end=record["end"],
                                    id=record["id"], tx=tx.hex(" "), rx=rx.hex(" "),
                                    status=f"{rx[1]:02X}", payload_bytes=len(rx)-6,
                                    sum8=f"{sum(rx[1:-1]) & 255:02X}", received=f"{rx[-1]:02X}"))
        overview.append(dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                             device=identify(data[1]), clock=controller_time(data[2]),
                             started=records[0]["time"], ended=records[-1]["end"],
                             exchanges=len(records), different_offsets=changes,
                             settings_differences=sorted(set(SETTINGS) & changes.keys()),
                             external_schedule=list(schedule(data)), external_roles=roles(data),
                             points={k: asdict(v) for k, v in decode(data).items()}))
    csv_file(dest/"frames.csv", packet_rows)
    csv_file(dest/"settings.csv", settings(origin))
    csv_file(dest/"map.csv", (dict(id=k, hex=f"{k:02X}", label=LABELS.get(k, "Unmapped"),
             bytes=len(origin[k]), changed=any(k in d for d in differences),
             comparison_block=k in SETTINGS, data=origin[k].hex(" ")) for k in IDS))
    (dest/"comparison.json").write_text(json.dumps(overview, indent=2, ensure_ascii=False)+"\n")
    return overview


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new private directory")
    args = parser.parse_args()
    for item in export(args.files, args.out):
        print(item["file"], item["exchanges"], "changed setting blocks", item["settings_differences"])
