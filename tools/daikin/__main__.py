"""Watch a two-circuit Daikin EWYE-CZ (R454C) without changing settings."""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
import sys
import time

from tools.thermia.modbus import ModbusError
from .profile import scan
from .recording import demo, record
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
