"""Read and record a Thermia Mega heat pump over Modbus TCP.

Only the experimental "set" command changes anything in the pump.
"""
import argparse
import csv
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .points import POINTS, VERSIONS, Point, alarm_inputs, inventory, recorded
from .recorder import (COLUMNS, GAP, Reader, clock, database, describe, find_event, label, readings,
                       record, report)
from .writer import CURVE, GENESIS, SETTINGS, allowed, change, degrees, fetch, present, span


def arguments(argv=None):
    cli = argparse.ArgumentParser(prog="python -m tools.thermia", description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    address = argparse.ArgumentParser(add_help=False)
    address.add_argument("host", help="IP address of the pump")
    address.add_argument("--port", type=int, default=502)
    address.add_argument("--unit", type=int, choices=range(1, 248), default=1, metavar="1-247")
    pump = argparse.ArgumentParser(add_help=False, parents=[address])
    pump.add_argument("--map", choices=VERSIONS,
                      help="use this register map without asking for the software version")
    stored = argparse.ArgumentParser(add_help=False)
    stored.add_argument("recording", type=Path)

    commands.add_parser("alarms", parents=[pump], help="show the active alarms")
    commands.add_parser("snapshot", parents=[pump], help="show the main readings once")
    sub = commands.add_parser("record", parents=[pump], help="record until Ctrl+C")
    sub.add_argument("recording", type=Path, help="SQLite file, one for each pump")
    sub.add_argument("--interval", type=float, default=5, help="seconds, at least 5")
    commands.add_parser("events", parents=[stored], help="list the recorded events")
    sub = commands.add_parser("report", parents=[stored], help="make an HTML page")
    sub.add_argument("page", type=Path)
    sub.add_argument("--event", type=int, help="only this event")
    sub = commands.add_parser("export", parents=[stored], help="save the readings as CSV")
    sub.add_argument("file", type=Path)
    sub.add_argument("--event", type=int, help="only this event")
    sub = commands.add_parser("scan", parents=[pump], help="save every address in the map")
    sub.add_argument("file", type=Path)
    sub.add_argument("--settings", action="store_true", help="settings only (FC01 and FC03)")
    commands.add_parser("settings", parents=[pump], help="show the settings that can be changed")
    sub = commands.add_parser("set", parents=[address], help="change one setting (experimental)")
    sub.add_argument("setting", choices=SETTINGS, metavar="setting", help=", ".join(SETTINGS))
    sub.add_argument("value", help="the new value, °C")
    sub.add_argument("--expect", required=True, metavar="VALUE",
                     help="the present value: nothing is written if the pump has another one")
    sub.add_argument("--journal", type=Path, default=Path("thermia-writes.jsonl"),
                     help="file that lists the changes (default: %(default)s)")
    sub = commands.add_parser("compare", help="show what differs between two scans")
    sub.add_argument("old", type=Path)
    sub.add_argument("new", type=Path)
    sub = commands.add_parser("catalog", help="search a register map without a pump")
    sub.add_argument("map", choices=VERSIONS)
    sub.add_argument("text", nargs="?", default="")

    args = cli.parse_args(argv)
    if args.command == "record" and not 5 <= args.interval < float("inf"):
        cli.error("the interval must be at least 5 seconds")
    if args.command == "report" and args.page.suffix != ".html":
        cli.error("the name of the page must end in .html")
    return args


def identify(reader):
    """Pick the register map for the pump's software version."""
    version = [reader.ask(point)["value"] for point in POINTS if point.name.startswith("software_")]
    if None in version:
        raise ValueError("The pump did not report its software version. Choose a map with --map.")
    major, minor, micro = map(int, version)
    name = "17.1" if major == 17 and minor >= 1 else str(major)
    if name not in VERSIONS:
        raise ValueError(f"There is no register map for Genesis {major}.{minor}. "
                         "Another one can be tried with --map.")
    print(f"Genesis {major}.{minor}.{micro}, register map {name}", flush=True)
    return name


def shown(row):
    if row is None:
        return "not read"
    unit = "" if row["value"] is None else row["unit"] or ""
    return f"{describe(row)} {unit}".strip()


def alarms(reader, version):
    rows = [reader.ask(point) for point in alarm_inputs(version)]
    active = [label(row["name"]) for row in rows if row["value"] == 1]
    print(f"{sum(row['value'] is not None for row in rows)} of {len(rows)} alarm inputs read, "
          f"{len(active)} active")
    for name in active:
        print("  " + name)


def settings(reader, version):
    now = present(reader)
    print(f"{'Setting':<16}{'Now':>10}   Can be set to")
    for name, setting in SETTINGS.items():
        place = (f" ({degrees(fetch(reader, 4, 20 + CURVE.index(name)))} outdoors)"
                 if name in CURVE else "")
        print(f"{name:<16}{degrees(now[setting.address]):>10}   "
              f"{span(*allowed(name, now))}{place}", flush=True)
    if version != str(GENESIS):
        print(f"Settings can be changed only on Genesis {GENESIS} so far.")


def scan(reader, version, path, settings_only):
    if path.exists():
        raise ValueError(f"{path} exists already. Choose another name.")
    rows = [row for row in inventory(version) if not settings_only or row["fc"] in (1, 3)]
    print(f"Reading {len(rows)} addresses, at least {len(rows) * GAP:.0f} seconds", flush=True)
    found = []
    for row in rows:
        kind = "u16" if row["word"] or row["fc"] < 3 else "s16"
        sample = reader.ask(Point(row["fc"], row["address"], row["name"], kind,
                                  row["divisor"], row["unit"] or ""))
        found.append({key: sample[key] for key in COLUMNS if key not in ("time", "latency_ms")})
    path.write_text(json.dumps({"map": version, "readings": found}, indent=1), encoding="utf-8")
    print(f"{sum(row['status'] == 'ok' for row in found)} of {len(found)} addresses answered")


def compare(*paths):
    scans = []
    for path in paths:
        content = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(content, dict) or "readings" not in content:
            raise ValueError(f"{path} is not a scan")
        scans.append({(row["fc"], row["address"]): row for row in content["readings"]})
    old, new = scans
    changed = 0
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        if before and after and (before["raw"], before["status"]) == (after["raw"], after["status"]):
            continue
        changed += 1
        print(f"FC{key[0]:02d}/{key[1]:<4} {(after or before)['name']}: "
              f"{shown(before)} -> {shown(after)}")
    print(f"{changed} of {len(old.keys() | new.keys())} addresses differ")


def catalog(version, words):
    for row in inventory(version):
        line = f"FC{row['fc']:02d}/{row['address']:<4} {row['name']}"
        if words.lower() in line.lower():
            scale = f"  /{row['divisor']}" if row["divisor"] != 1 else ""
            print(f"{line}{scale} {row['unit'] or ''}".rstrip() + f"  (page {row['page']})")


def export(db, path, event):
    with path.open("x", newline="", encoding="utf-8-sig") as file:
        table = csv.writer(file)
        table.writerow(COLUMNS)
        for row in readings(db, event):
            stamp = datetime.fromtimestamp(row["time"]).astimezone()
            table.writerow([stamp.isoformat(timespec="milliseconds"), *row[1:]])


def use_recording(args):
    if not args.recording.is_file():
        raise ValueError(f"{args.recording} was not found")
    uri = args.recording.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        if args.command == "events":
            for event in db.execute("SELECT * FROM events ORDER BY id"):
                print(f"{event['id']:>4}  {clock(event['time'])}  {label(event['name'])}")
        elif args.command == "report":
            report(db, args.page, args.event)
        else:
            export(db, args.file, None if args.event is None else find_event(db, args.event))


def main(argv=None):
    args = arguments(argv)
    if args.command == "compare":
        return compare(args.old, args.new)
    if args.command == "catalog":
        return catalog(args.map, args.text)
    if "host" not in args:
        return use_recording(args)
    reader = Reader(args.host, args.port, args.unit)
    try:
        if args.command == "set":
            return not change(reader, args.setting, args.value, args.expect, args.journal)
        version = args.map or identify(reader)
        if args.command == "settings":
            settings(reader, version)
        elif args.command == "alarms":
            alarms(reader, version)
        elif args.command == "snapshot":
            for point in recorded(version):
                if point in POINTS:
                    print(f"{label(point.name):<34}{shown(reader.ask(point))}", flush=True)
        elif args.command == "scan":
            scan(reader, version, args.file, args.settings)
        else:
            points = recorded(version)
            print(f"Recording {len(points)} points to {args.recording}. Stop with Ctrl+C.", flush=True)
            reports = args.recording.with_name(args.recording.stem + "-reports")
            with closing(database(args.recording)) as db:
                if not record(reader, db, points, reports, args.interval, log=log):
                    return 1
    finally:
        reader.close()


def log(text):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}", flush=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Stopped")
    except (OSError, ValueError, sqlite3.Error) as error:
        sys.exit(str(error))
