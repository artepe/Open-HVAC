"""Evaluate the compiler's internal-only XML subset using serialized point tables.
Reads local data only. It never loads a shared library or contacts a controller.
"""

import argparse
import json
import operator
import struct
from pathlib import Path

from ouflex_model import SOFT, Device, Record, digest, manifest, read_files, require

CALENDAR = ("Year", "Month", "Day", "DayOfWeek", "Hour", "Min", "Sec")
OPERATORS = {"Add": operator.add, "Subtract": operator.sub, "Multiply": operator.mul}


def single(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def verify_tree(files, *, expected=None, wiring=None, constants=None, hashes=None):
    """Check topology, then interpret a full minute from pin references and stored scalars."""
    if hashes is not None:
        require(isinstance(hashes, dict) and manifest(files) == hashes, "build manifest mismatch")
    device = Device(files)
    device.audit()
    groups = device.root.findall("application")
    require(len(groups) == 1 and groups[0].get("execution_interval") == "1000",
            "expected one internal 1 s application")
    group = groups[0].get("name")
    path = f"objects/{group}/objects/{SOFT}"
    records = {r.oid: r for r in device.tables.get(path, [])}
    require(records and all(isinstance(r, Record) and r.datatype == 8 for r in records.values()),
            "expected internal numeric softpoints")
    require(all(r.reconstruct_softpoint().raw == r.raw and r.raw[140:144] == b"\0\0\xff\0"
                for r in records.values()), "unrecognized softpoint layout")
    require(not records.keys() & {row[0] for row in device.board + device.mapping},
            "an internal point is externally mapped")
    outputs, used, clock, instructions = {}, set(), None, []
    for block in groups[0]:
        require(block.get("filename").startswith("libOumanComponents."), "unknown primitive library")
        op = block.get("filename").removeprefix("libOumanComponents.")
        key = block.get("name")
        require(key.startswith(group + "."), "block outside generated group")
        ports = tuple(pin.get("name") for pin in block)
        links = [int(pin.get("object_id")) for pin in block]
        if op == "DateTime":
            require(clock is None and not instructions and ports == CALENDAR, "invalid clock signature")
            clock = links[-1]
            first_output = 0
        else:
            require(op in OPERATORS and ports == ("A", *(f"B{i}" for i in range(1, 9)), "Output")
                    and all(links[:2]) and not any(links[2:9]), "invalid arithmetic signature")
            first_output = 9
            instructions.append((key, op, links[0], links[1], links[-1]))
        for i, pin in enumerate(block):
            oid = links[i]
            require(int(pin.get("type")) == int(i >= first_output)
                    and pin.get("property_id") == ("85" if oid else "0")
                    and pin.get("arrayindex") == "4294967295", "invalid scalar pin")
            if oid == 0:
                require(i < first_output, "missing output")
                continue
            require(oid in records, "reference outside internal table")
            used.add(oid)
            if i >= first_output:
                require(oid not in outputs and records[oid].stored_word == 0 and
                        records[oid].name == f"{key}.{ports[i]}".encode(), "unexpected output record")
                outputs[oid] = key
    require(instructions, "missing arithmetic block")
    if wiring is not None:
        require(instructions == wiring, "serialized connections differ from graph")
    stored = {oid: (r.name.decode("ascii"), single(r.stored_scalar))
              for oid, r in records.items() if oid not in outputs}
    if constants is not None:
        require(stored == constants, "serialized constants differ from graph")
    initial = {oid: n for oid, (_, n) in stored.items()}
    require(all(-100 <= n <= 100 for n in initial.values()), "invalid constant")
    results = []
    for second in range(60):
        values = initial.copy()
        if clock is not None:
            values[clock] = float(second)
        for key, op, left, right, dest in instructions:
            require(left in values and right in values, f"unavailable input for {key}")
            value = single(OPERATORS[op](values[left], values[right]))
            require(-100 <= value <= 100, f"out of range at {key}")
            values[dest] = value
        results.append({key: values[dest] for key, _, _, _, dest in instructions})
        if expected is not None:
            require(expected[second] == results[-1], f"serialized result differs at second {second}")
    return dict(application=group, table_sha256=digest(files[path]), seconds=len(results),
                arithmetic_blocks=len(instructions), clock=clock, unused_constants=len(records.keys() - used),
                cycle=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device")
    parser.add_argument("--build", type=Path, help="check all files against a trusted build.json")
    args = parser.parse_args()
    try:
        hashes = None
        if args.build:
            report = json.loads(args.build.read_text())
            require(isinstance(report, dict) and isinstance(report.get("generated"), dict),
                    "invalid build report")
            hashes = report["generated"].get("hashes")
            require(isinstance(hashes, dict) and hashes, "missing build manifest")
        print(json.dumps(verify_tree(read_files(args.device)[0], hashes=hashes), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
