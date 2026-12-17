"""One private EH-203 2.18 capture or offline replay. Run with python -m tools.eh203_capture."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from ouman_native.eh203 import identify, native_data
from ouman_native.protocol import ProtocolError, Rejected, read_request
from ouman_native.serial_client import Client

# Prior EH-203 Manager QUICK_IDS, excluding event block 46. No address sweep.
IDS = (*range(1, 46), 47, *range(49, 67), *range(95, 102))
SETTINGS = (*range(4, 15), 16, 44, 47, 65, 66)


def decode_read(rx, address):
    if address not in IDS:
        raise ProtocolError("Address outside the documented capture set")
    return native_data(rx, address)


def capture(port, path, *, settings_only=False, expected=None):
    if not port or port == "auto":
        raise ValueError("An explicit serial port is required")
    ids = SETTINGS if settings_only else IDS[1:]
    with open(path, "x", opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
        def trace(utc, direction, data, address):
            row = dict(time=utc, direction=direction, id=address, hex=data.hex(" "))
            print(json.dumps(row), file=output, flush=True)

        with Client(port, trace=trace, gap=0.55, strict=True, response_decoder=decode_read) as client:
            identity = client.read(1)
            if (identify(identity)["firmware"] != "2.18" or identity[4:8] != b"203\0"
                    or expected is not None and identity != expected):
                raise ProtocolError("Expected the same EH-203 2.18")
            for address in ids:
                try:
                    client.read(address)
                except Rejected:
                    print(f"ID {address} rejected")
                if address in (17, 35, 55) and client.read(1) != identity:
                    raise ProtocolError("Identity changed during capture")
            if client.read(1) != identity:
                raise ProtocolError("Identity changed at end of capture")


def replay(path):
    """Reassemble fragmented reads, independently validating both directions."""
    records = []
    for line in path.read_text().splitlines():
        row = json.loads(line)
        data = bytes.fromhex(row["hex"])
        if row["direction"] == "TX":
            if len(data) != 6 or data != read_request(data[4]) or data[4] not in IDS:
                raise ProtocolError("Invalid request")
            records.append(dict(time=row["time"], id=data[4], tx=data, rx=b""))
        elif row["direction"] == "RX" and records:
            records[-1]["rx"] += data
            records[-1]["end"] = row["time"]
        else:
            raise ProtocolError("Unpaired traffic")
        if "id" in row and row["id"] != records[-1]["id"]:
            raise ProtocolError("Trace address mismatch")
    if not records:
        raise ProtocolError("Empty capture")
    for record in records:
        try:
            record["data"] = decode_read(record["rx"], record["id"])
        except Rejected:
            record["data"] = None
    return records


def blocks(path):
    return blocks_from_records(replay(path))


def blocks_from_records(records):
    data = {}
    for record in records:
        address = record["id"]
        payload = record["data"]
        if address in data and data[address] != payload:
            raise ProtocolError(f"Inconsistent duplicate ID {address}")
        if payload is not None:
            data[address] = payload
    identify(data[1])
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--port", help="create a NEW file with a single paced capture")
    parser.add_argument("--settings-only", action="store_true")
    args = parser.parse_args()
    if args.port:
        capture(args.port, args.trace, settings_only=args.settings_only)
    data = blocks(args.trace)
    print(json.dumps(dict(device=identify(data[1]), sizes={k: len(v) for k, v in data.items()})))


if __name__ == "__main__":
    main()
