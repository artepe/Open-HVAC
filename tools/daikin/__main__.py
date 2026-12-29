"""Watch a two-circuit Daikin EWYE-CZ (R454C) without changing settings."""
import argparse
from contextlib import nullcontext
import csv
from datetime import datetime, timezone
from pathlib import Path
import sys
import time

from tools.thermia.modbus import ModbusError
from .profile import ALARMS, BLOCKS, PUMP_BLOCKS, active_alarms, readings, scan
from .transport import connection


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def live(args):
    with connection(args) as read:
        count = 0
        while not args.count or count < args.count:
            started = utc()
            words = scan(read, args.base, args.pump)
            yield started, utc(), words
            count += 1
            if not args.count or count < args.count:
                time.sleep(args.interval)


def demo():
    """Synthetic changes, including two alarms seen in the same scan."""
    words = {addr: 0 for start, count in BLOCKS + PUMP_BLOCKS for addr in range(start, start + count)}
    words.update({11: 3, 12: 425, 13: 560, 14: 1000, 15: 3, 16: 382, 17: 420,
                  24: 65536 - 38, 101: 1, 153: 71, 157: 39, 300: 2, 400: 2,
                  321: 1, 421: 1, 325: 540, 425: 580, 326: 500, 426: 520})
    for second, changes in enumerate(({}, {62: 1}, {398: 256, 498: 256},
                                      {398: 0, 498: 0, 62: 0}, {299: 2048, 157: 0})):
        stamp = f"2026-01-01T00:00:{second * 5:02d}+00:00"
        words.update(changes)
        yield stamp, stamp, words.copy()


def record(samples, output, source):
    """Compare only complete scans. An existing alarm at startup has an unknown start time."""
    previous = writer = None
    for start, end, words in samples:
        active = active_alarms(words)
        baseline = previous is None
        row = dict(source=source, start_utc=start, end_utc=end, **readings(words),
                   baseline=int(baseline), active=" | ".join(sorted(active)),
                   appeared="" if baseline else " | ".join(sorted(active - previous)),
                   cleared="" if baseline else " | ".join(sorted(previous - active)))
        row.update({f"raw_{address}": words[address] for address in sorted(ALARMS)})
        if output is not None:
            if writer is None:
                writer = csv.DictWriter(output, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            output.flush()
        pump = (f"  pump {row['pump_pct']}%  dP {row['unit_dp_kPa']} kPa"
                if "pump_pct" in row else "")
        print(f"{start}  {source}  status {row['status']}  in {row['inlet_C']:.1f} C  "
              f"out {row['outlet_C']:.1f} C  defrost {row['defrost']}  "
              f"pump request {row['pump_request']}{pump}  "
              f"C1 {row['c1_capacity_pct']:.1f}%  C2 {row['c2_capacity_pct']:.1f}%", flush=True)
        if baseline:
            print("  Initially active:", row["active"] or "none", flush=True)
        for key in ("appeared", "cleared"):
            if row[key]:
                print(f"  {key.capitalize()}: {row[key]}", flush=True)
        previous = active


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="show synthetic samples offline")
    mode.add_argument("--device", help="local serial port of a dedicated Modbus RTU segment")
    mode.add_argument("--host", help="IP or name of a Modbus TCP endpoint")
    parser.add_argument("--unit", type=int, help="Modbus station address (1 to 247)")
    parser.add_argument("--port", type=int, help="TCP port (default 502)")
    parser.add_argument("--baud", type=int)
    parser.add_argument("--parity", choices=("N", "E", "O"))
    parser.add_argument("--stop-bits", type=int, choices=(1, 2))
    parser.add_argument("--base", type=int, choices=(0, 1), default=1,
                        help="subtract from printed register numbers (default 1)")
    parser.add_argument("--pump", action="store_true", help="also read pump speed and unit pressure drop")
    parser.add_argument("--count", type=int, default=1, help="live scans, 0 until Ctrl+C (default 1)")
    parser.add_argument("--interval", type=int, default=5, help="seconds between live scans (default 5)")
    parser.add_argument("--csv", type=Path, help="save a new CSV; existing files are never replaced")
    args = parser.parse_args(argv)
    if not args.demo and (args.unit is None or not 1 <= args.unit <= 247):
        parser.error("Specify --unit between 1 and 247")
    if args.count < 0 or args.interval < 1:
        parser.error("Use a nonnegative count and a positive interval")
    if args.device is not None:
        if not args.device.strip() or not (args.baud and args.baud > 0 and args.parity and args.stop_bits):
            parser.error("RTU requires a device, --baud, --parity and --stop-bits from the panel")
    elif any(x is not None for x in (args.baud, args.parity, args.stop_bits)):
        parser.error("Serial options require --device")
    if args.host is not None and not args.host.strip():
        parser.error("Specify a TCP host")
    if args.port is not None and (not args.host or not 1 <= args.port <= 65535):
        parser.error("--port requires --host and a port between 1 and 65535")
    args.port = args.port or 502
    source = "demo" if args.demo else f"{'RTU' if args.device else 'TCP'} unit {args.unit} base {args.base}"
    try:
        with args.csv.open("x", encoding="utf-8", newline="") if args.csv else nullcontext() as output:
            record(demo() if args.demo else live(args), output, source)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, ModbusError, ImportError) as exc:
        print(f"Recording stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
