#!/usr/bin/env python3
"""Receive F1355 LOG.SET telemetry forwarded by a NibeGW gateway."""
import argparse
import csv
import ipaddress
import json
import math
import re
import socket
import sys
import time
from datetime import datetime, timezone
from functools import reduce
from operator import xor
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name("registers.json").read_text(encoding="utf-8"))
REGISTERS = {int(address): point for address, point in CATALOG["registers"].items()}
CSV_FIELDS = ("timestamp", "model", "register", "key", "value", "unit", "status")


def frames(datagram):
    """Validate all frames before exposing any data from a datagram."""
    decoded = []
    offset = 0
    while offset < len(datagram):
        if datagram[offset] in (0x06, 0x15):
            offset += 1
            continue
        if datagram[offset] != 0x5C or offset + 6 > len(datagram):
            raise ValueError("Invalid NibeGW frame header")
        end = offset + 6 + datagram[offset + 4]
        if end > len(datagram):
            raise ValueError("Truncated NibeGW frame")
        checksum = reduce(xor, datagram[offset + 1:end - 1], 0)
        if datagram[end - 1] != (0xC5 if checksum == 0x5C else checksum):
            raise ValueError("Invalid NibeGW checksum")
        payload = datagram[offset + 5:end - 1]
        if b"\x5c" in payload.replace(b"\x5c\x5c", b""):
            raise ValueError("Invalid NibeGW byte escaping")
        decoded.append((datagram[offset + 1:offset + 3], datagram[offset + 3],
                        payload.replace(b"\x5c\x5c", b"\x5c")))
        offset = end
    return decoded


def decode_table(payload):
    if len(payload) % 4:
        raise ValueError("Incomplete LOG.SET row")
    words = {}
    for offset in range(0, len(payload), 4):
        address = int.from_bytes(payload[offset:offset + 2], "little")
        if address == 0xFFFF:
            continue
        word = payload[offset + 2:offset + 4]
        if address in words and words[address] != word:
            raise ValueError("Conflicting LOG.SET words")
        words[address] = word

    for address in sorted(words):
        if address not in REGISTERS:
            continue
        point = REGISTERS[address]
        width = int(point["size"][1:]) // 8
        data = words[address]
        if width == 4:
            if address + 1 not in words:
                continue
            data += words[address + 1]
        signed = point["size"].startswith("s")
        raw = int.from_bytes(data[:width], "little", signed=signed)
        sentinel = -(1 << (width * 8 - 1)) if signed else (1 << (width * 8)) - 1
        value = raw if point["factor"] == 1 else raw / point["factor"]
        if raw == sentinel:
            value = None
        if point["entity_type"] == "binary_sensor":
            value = bool(raw) if raw in (0, 1) else None
        result = {key: entry for key, entry in point.items()
                  if key in ("key", "label", "unit", "entity_type", "device_class", "state_class")}
        result.update(register=address, value=value,
                      status="available" if value is not None else "unavailable")
        if "states" in point and value is not None:
            result["state_label"] = point["states"].get(str(raw))
        yield result


class NibeF1355:
    def __init__(self, assume_f1355=False):
        self.model = "F1355" if assume_f1355 else None
        self.identity = "configured" if assume_f1355 else None
        self.firmware = None

    def decode(self, datagram):
        tables = []
        identity = None
        for address, command, payload in frames(datagram):
            if command == 0x6D:
                if len(payload) < 4:
                    raise ValueError("Incomplete product information")
                model = payload[3:].decode("ascii").strip("\x00 ").upper()
                identity = (model, int.from_bytes(payload[1:3], "big"))
            elif address == b"\x00\x20" and command == 0x68:
                tables.append(list(decode_table(payload)))

        if identity:
            model, self.firmware = identity
            if re.search(r"(?<![A-Z0-9])F1355(?![A-Z0-9])", model) is None:
                raise RuntimeError(f"Gateway reports {model!r}; expected F1355")
            self.model = "F1355"
            self.identity = "gateway_product_info"
        if not self.model:
            return []
        return [point for table in tables for point in table]


class ScadaView:
    def __init__(self, gateway, timeout):
        self.gateway = gateway
        self.timeout = timeout
        self.points = {}
        self.last_frame = None
        self.next_refresh = 0

    def update(self, points, now):
        self.last_frame = now
        for point in points:
            self.points[point["register"]] = (point, now)

    def render(self, driver, now):
        if self.last_frame is None:
            status = "WAITING FOR TELEMETRY"
        elif now - self.last_frame >= self.timeout:
            status = "STALE TELEMETRY"
        else:
            status = "RECEIVING"
        lines = [
            f"NIBE F1355 | {status} | gateway {self.gateway}",
            f"Model: {driver.identity or 'unconfirmed'} | Firmware: "
            f"{driver.firmware if driver.firmware is not None else 'unknown'}",
            "",
            f"{'Register':<9} {'Point':<41} {'Value':>14}  {'Unit':<7} {'Age':>6}  Status",
        ]
        for address, (point, received) in sorted(self.points.items()):
            age = now - received
            value = point.get("state_label") or point["value"]
            quality = "stale" if age >= self.timeout else point["status"]
            lines.append(f"{address:<9} {point['label']:<41} "
                         f"{str(value) if value is not None else '—':>14}  "
                         f"{point['unit'] or '':<7} {age:5.0f}s  {quality}")
        print("\033[2J\033[H" + "\n".join(lines), flush=True)
        self.next_refresh = now + 1


def run(args, csv_handle):
    driver = NibeF1355(args.assume_f1355)
    view = ScadaView(args.gateway, args.timeout) if args.scada else None
    writer = csv.DictWriter(csv_handle, CSV_FIELDS, extrasaction="ignore") if csv_handle else None
    if writer and csv_handle.tell() == 0:
        writer.writeheader()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind((args.bind, args.port))
        deadline = time.monotonic() + args.timeout
        while True:
            now = time.monotonic()
            if view:
                if now >= view.next_refresh:
                    view.render(driver, now)
                receiver.settimeout(view.next_refresh - now)
            else:
                remaining = deadline - now
                if remaining <= 0:
                    break
                receiver.settimeout(remaining)
            try:
                packet, (sender, _) = receiver.recvfrom(65535)
            except socket.timeout:
                if view:
                    continue
                break
            if sender != args.gateway:
                continue
            try:
                points = driver.decode(packet)
            except ValueError as error:
                print(f"Ignored datagram: {error}", file=sys.stderr)
                continue
            if view:
                if not points:
                    continue
                view.update(points, time.monotonic())
            elif not any(point["status"] == "available" for point in points):
                continue
            timestamp = datetime.now(timezone.utc).isoformat()
            if args.terminal:
                if sys.stdout.isatty():
                    print("\033[2J\033[H", end="")
                print(f"{driver.model}  {timestamp}  {driver.identity}")
                for point in points:
                    value = point.get("state_label") or point["value"]
                    print(f"{point['register']}  {point['label']:<38} {value!s:>10} {point['unit'] or ''}")
                sys.stdout.flush()
            elif not view:
                print(json.dumps({"timestamp": timestamp, "model": driver.model,
                                  "identity": driver.identity, "firmware": driver.firmware,
                                  "points": points}, ensure_ascii=False), flush=True)
            if writer:
                writer.writerows(dict(point, timestamp=timestamp, model=driver.model) for point in points)
                csv_handle.flush()
            if args.once:
                return
            deadline = time.monotonic() + args.timeout
    raise RuntimeError("No usable F1355 LOG.SET telemetry before timeout "
                       f"(identity: {driver.identity or 'unconfirmed'})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", required=True, type=lambda s: str(ipaddress.IPv4Address(s)))
    parser.add_argument("--bind", default="0.0.0.0", type=lambda s: str(ipaddress.IPv4Address(s)))
    parser.add_argument("--port", type=int, default=9999)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--assume-f1355", action="store_true", help="Use a manually confirmed model")
    parser.add_argument("--once", action="store_true")
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--terminal", action="store_true", help="Show the latest LOG.SET frame")
    display.add_argument("--scada", action="store_true",
                         help="Monitor live points and stale data continuously in a terminal")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("Use a port between 1 and 65535 and a finite positive timeout")
    if args.scada and (args.once or not sys.stdout.isatty()):
        parser.error("--scada requires an interactive terminal and continuous reception")
    try:
        if args.csv:
            with args.csv.open("a", encoding="utf-8", newline="") as handle:
                run(args, handle)
        else:
            run(args, None)
    except (OSError, RuntimeError) as error:
        print(f"nibe_live: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
