"""Record private measurements or review a local SQLite recording offline."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from itertools import islice
import os
from pathlib import Path
import signal
import sqlite3
import threading

from .history import database, export_csv, history, save
from .readers import MODELS
from .record import collect, example
from .report import render

MAX_REPORT = 10_000


def timestamp(text):
    try:
        dt = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
        if dt.tzinfo is None:
            raise ValueError
        delta = dt.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
        # Both ends of [since, until) round up on the integer millisecond grid.
        return (delta // timedelta(microseconds=1) + 999) // 1000
    except (ValueError, OverflowError, OSError):
        raise argparse.ArgumentTypeError("Use a timestamp with offset, e.g. 2026-01-01T00:00:00Z") from None


def positive(text):
    value = int(text)
    if not 1 <= value <= 1_000_000:
        raise argparse.ArgumentTypeError("Choose a positive integer up to 1000000")
    return value


def private_output(path):
    return open(path, "x", encoding="utf-8", newline="",
                opener=lambda name, flags: os.open(name, flags, 0o600))


def export(args):
    html = args.action == "report"
    if args.out.suffix.lower() != (".html" if html else ".csv"):
        raise ValueError("Choose .html for a report or .csv for an export")
    if args.since >= args.until:
        raise ValueError("--since must precede --until")
    with database(args.db) as db:
        rows = history(db, args.since, args.until)
        if html:
            samples = list(islice(rows, MAX_REPORT + 1))
            if len(samples) > MAX_REPORT:
                raise ValueError("Over 10000 polls. Narrow the report with --since and --until")
            page = render(samples)
        with private_output(args.out) as output:
            if html:
                output.write(page)
            else:
                export_csv(rows, output)
    print("Created private " + ("offline report." if html else "CSV export."))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("record", "Read one explicit local serial device at regular intervals"),
        ("demo", "Create a new database with a simulated day, without a controller"),
        ("csv", "Export readings and gaps to a new CSV file"),
        ("report", "Create a new offline HTML trend for up to 10000 polls"),
    ):
        cmd = actions.add_parser(name, help=description, allow_abbrev=False)
        cmd.add_argument("--db", type=Path, required=True, help="Local .sqlite file for one device")
        if name == "record":
            cmd.add_argument("--model", choices=MODELS, required=True)
            cmd.add_argument("--port", required=True, help="Exclusive local device path")
            cmd.add_argument("--interval", type=positive, default=60, help="Seconds, minimum 30 (default 60)")
            cmd.add_argument("--count", type=positive, help="Polls before exit (default continuous)")
            cmd.add_argument("--keep-days", type=positive, help="Delete older cycles, default keep all")
        elif name != "demo":
            cmd.add_argument("--out", type=Path, required=True)
            cmd.add_argument("--since", type=timestamp, default=0, help="Inclusive ISO time with UTC offset")
            cmd.add_argument("--until", type=timestamp, default=2**63 - 1, help="Exclusive ISO time with UTC offset")
    args = parser.parse_args(argv)
    try:
        if args.action == "demo":
            with database(args.db, "demo") as db:
                save(db, example())
            print("Saved 288 simulated polls. No device was opened.")
        elif args.action == "record":
            if args.interval < 30:
                parser.error("--interval must be at least 30 seconds")
            if not args.port.strip() or args.port.strip().lower() == "auto" or "://" in args.port:
                parser.error("Choose an explicit local serial port")
            stop = threading.Event()
            with database(args.db, args.model) as db:
                previous = {sig: signal.signal(sig, lambda *_: stop.set())
                            for sig in (signal.SIGINT, signal.SIGTERM)}
                try:
                    return collect(db, args.model, args.port, interval=args.interval,
                                   count=args.count, keep_days=args.keep_days, stop=stop)
                finally:
                    for sig, handler in previous.items():
                        signal.signal(sig, handler)
        else:
            export(args)
    except FileExistsError:
        parser.error("Output already exists. Choose a new file.")
    except sqlite3.Error:
        parser.error("Cannot use the recording. Check its format, permissions, locks and free space.")
    except ImportError:
        parser.error("Install pyserial 3.5 in the current Python environment for live reads")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
