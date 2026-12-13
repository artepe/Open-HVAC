#!/usr/bin/env python3
"""Read-only Thermia Genesis snapshots, SQLite recorder and service reports."""
import argparse
import csv
import html
import json
import math
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from thermia_analysis import analyze, refrigerant_states
from thermia_readonly import ModbusException, POINTS, read

FAST = {
    "phase_alarm", "inverter_alarm", "inverter_communication_alarm",
    "sum_alarm", "compressor_rpm", "compressor_command", "inverter_temperature",
}
EXTRA = [
    (4, 54, "compressor_percent", 100, False, "%"),
    (4, 83, "meter_energy", 10, False, "kWh"),
    *[(4, 69 + phase, f"meter_l{phase + 1}_current", 100, False, "A") for phase in range(3)],
    *[(4, 72 + phase, f"meter_l{phase + 1}_voltage", 100, False, "V") for phase in range(3)],
    *[(4, 78 + phase, f"meter_l{phase + 1}_power", 1, True, "W") for phase in range(3)],
]
CATALOG = POINTS + EXTRA
ALARMS = {point[2] for point in CATALOG if point[2].endswith("_alarm")}
COLUMNS = ("time", "fc", "address", "name", "raw", "value", "unit", "quality", "latency_ms")


class Reader:
    def __init__(self, host, port, unit):
        self.target = host, port
        self.unit = unit
        self.sock = None
        self.transaction = 0
        self.next_request = 0

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def sample(self, point):
        fc, address, name, scale, signed, unit = point
        time.sleep(max(0, self.next_request - time.monotonic()))
        start = time.monotonic()
        stamp = time.time()
        raw = value = None
        quality = "response_received"
        try:
            if self.sock is None:
                self.sock = socket.create_connection(self.target, timeout=3)
            self.transaction = (self.transaction + 1) % 65536
            count = 2 if scale == 0 or name == "meter_energy" else 1
            words = read(self.sock, self.unit, self.transaction, fc, address, count)
            raw = ":".join(f"{word:04x}" for word in words)
            if scale is None:
                quality = "raw_only"
            elif name == "meter_energy":
                value = ((words[1] << 16) | words[0]) / scale
            elif count == 2:
                value = (words[0] << 16) | words[1]
            else:
                number = words[0]
                if signed and number >= 32768:
                    number -= 65536
                value = number / scale
        except ModbusException as error:
            quality = str(error)
        except OSError as error:
            self.close()
            quality = "transport_error" if error.errno not in (1, 13) else "access_denied"
        latency = (time.monotonic() - start) * 1000
        self.next_request = time.monotonic() + 0.2
        return dict(zip(COLUMNS, (stamp, fc, address, name, raw, value, unit, quality, latency)))


def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
            time REAL, fc INTEGER, address INTEGER, name TEXT, raw TEXT,
            value REAL, unit TEXT, quality TEXT, latency_ms REAL
        );
        CREATE INDEX IF NOT EXISTS sample_time ON samples(time);
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, time REAL, name TEXT, post_until REAL
        );
    """)
    return db


def save(db, sample):
    name = sample["name"]
    quality = sample["quality"]
    alarm = name in ALARMS and quality == "response_received"
    transport = quality in {"transport_error", "access_denied"}
    with db:
        if alarm:
            previous = db.execute(
                "SELECT value FROM samples WHERE name=? AND quality=? ORDER BY rowid DESC LIMIT 1",
                (name, quality),
            ).fetchone()
            active = sample["value"] == 1 and (previous is None or previous[0] != 1)
        elif transport:
            previous = db.execute("SELECT quality FROM samples ORDER BY rowid DESC LIMIT 1").fetchone()
            active = previous is None or previous[0] != quality
            name = quality
        else:
            active = False
        db.execute("INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", tuple(sample[c] for c in COLUMNS))
        if active:
            db.execute("INSERT INTO events(time, name, post_until) VALUES (?, ?, ?)",
                       (sample["time"], name, sample["time"] + 900))


def record(reader, db, interval, cycles, reports=None):
    cycle = offset = failures = 0
    fast = [p for p in CATALOG if p[2] in FAST]
    slow = [p for p in CATALOG if p[2] not in FAST]
    while not cycles or cycle < cycles:
        start = time.monotonic()
        for point in fast + [slow[offset]]:
            sample = reader.sample(point)
            save(db, sample)
            quality = sample["quality"]
            if quality == "access_denied":
                return 1
            if quality == "transport_error":
                failures += 1
                break
            failures = 0
        else:
            offset = (offset + 1) % len(slow)
        if reports:
            for event in db.execute("SELECT id FROM events WHERE post_until <= ?", (time.time(),)):
                path = reports / f"event-{event[0]}.html"
                if not path.exists():
                    report(db, event[0], path)
        cycle += 1
        if not cycles or cycle < cycles:
            delay = max(interval, min(60, interval * 2 ** min(failures, 5)))
            time.sleep(max(0, delay - (time.monotonic() - start)))
    return 0


def samples(db, event_id=None):
    if event_id is None:
        return db.execute("SELECT * FROM samples ORDER BY time, rowid")
    event = db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    if event is None:
        raise ValueError(f"Tapahtumaa {event_id} ei löydy")
    return db.execute("SELECT * FROM samples WHERE time BETWEEN ? AND ? ORDER BY time, rowid",
                      (event["time"] - 1800, event["post_until"]))


def report(db, event_id, path):
    event = db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone() if event_id else None
    latest = {}
    trends = {}
    for row in samples(db, event_id):
        latest[row["name"]] = dict(row)
        if row["name"] in FAST and row["value"] is not None:
            trends.setdefault(row["name"], []).append((row["time"], row["value"]))
    charts = []
    for name, points in trends.items():
        t0, t1 = ((event["time"] - 1800, event["post_until"]) if event
                  else (points[0][0], points[-1][0]))
        lo, hi = min(v for _, v in points), max(v for _, v in points)
        dots = "".join(
            f'<circle cx="{10 + 480 * (t - t0) / (t1 - t0 or 1):.2f}" '
            f'cy="{90 - 80 * (v - lo) / (hi - lo or 1):.2f}" r="2"/>'
            for t, v in points
        )
        marker = '<line x1="330" x2="330" y1="0" y2="100" stroke="#f59e0b"/>' if event else ""
        charts.append(f'<figure><figcaption>{html.escape(name)} ({lo:g}–{hi:g})</figcaption>'
                      f'<svg viewBox="0 0 500 100" fill="#67e8f9">{marker}{dots}</svg></figure>')
    rows = []
    for row in latest.values():
        cells = [row["name"], row["value"] if row["value"] is not None else "Puuttuu",
                 row["unit"], row["raw"] or "", row["quality"], f'{row["latency_ms"]:.1f}']
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(cell))}</td>" for cell in cells) + "</tr>")
    title = html.escape(event["name"]) if event else "Tallenteen yhteenveto"
    document = f"""<!doctype html><html lang="fi"><meta charset="utf-8">
<title>Thermia – {title}</title><style>
body{{font:16px system-ui;background:#17212b;color:#e5edf5;margin:2rem}}
table{{border-collapse:collapse}}td,th{{text-align:left;padding:.35rem;border-bottom:1px solid #485666}}
svg{{width:min(100%,500px);background:#101820}}
@media print{{body{{background:white;color:black}}}}
</style><h1>{title}</h1><p>LVIS Turku Tiimi</p>
<p>Arvot ovat Modbus-vastauksista. Anturien asennus ja fysikaalinen kelpoisuus
edellyttävät laitekohtaista varmennusta. Oranssi viiva osoittaa hälytyshetken.</p>
{''.join(charts)}<h2>Viimeisin vastaus kullekin parametrille</h2>
<table><thead><tr><th>Parametri<th>Arvo<th>Yksikkö<th>Raaka-arvo<th>Laatu<th>Vaste (ms)
<tbody>{''.join(rows)}</table></html>"""
    if path.suffix.casefold() == ".pdf":
        try:
            subprocess.run(["weasyprint", "-", str(path)], input=document, text=True, check=True)
        except FileNotFoundError as error:
            raise ValueError("PDF export requires the weasyprint command") from error
        return
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(document, encoding="utf-8")
    temp.replace(path)


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("discover", "info", "scan", "live", "alarms", "inverter", "refrigerant",
                 "hgw", "energy", "settings", "snapshot", "record"):
        sub = commands.add_parser(name)
        sub.add_argument("host", help="authorized pump address")
        sub.add_argument("--port", type=int, default=502)
        sub.add_argument("--unit", type=int, choices=range(1, 248), metavar="1–247", default=1)
        if name in {"live", "record"}:
            sub.add_argument("--interval", type=float, default=5)
            sub.add_argument("--cycles", type=int, default=0, help="0 runs until interrupted")
        if name == "refrigerant":
            sub.add_argument("--atmospheric-bar", type=float)
            sub.add_argument("--coolprop", action="store_true", help="estimate R410A cycle states")
        if name in {"scan", "settings"}:
            sub.add_argument("--map-version", choices=("auto", "10", "12", "14", "17.1"),
                             default="auto" if name == "scan" else None)
        if name == "record":
            sub.add_argument("--db", type=Path, required=True, help="separate local database per device")
            sub.add_argument("--reports", type=Path)
    for name in ("report", "dashboard", "export"):
        sub = commands.add_parser(name)
        sub.add_argument("db", type=Path)
        sub.add_argument("--event", type=int)
        if name == "export":
            sub.add_argument("--format", choices=("json", "csv"), default="json")
        else:
            sub.add_argument("output", type=Path)
    catalog = commands.add_parser("catalog", help="browse documented registers offline")
    catalog.add_argument("version", choices=("10", "12", "14", "17.1"))
    catalog.add_argument("--search", default="")
    compare = commands.add_parser("compare")
    compare.add_argument("old", type=Path)
    compare.add_argument("new", type=Path)
    return cli


def inventory(version):
    index = json.loads(Path(__file__).with_name("thermia_register_index.json").read_text())
    names = index.get("names", {}).get(version, {})
    if version in ("14", "17.1"):
        labels = Path(__file__).with_name("thermia_map_labels.json")
        names = json.loads(labels.read_text(encoding="utf-8"))[version]
    for row in index["versions"][version]:
        result = dict(zip(index["columns"], row))
        fc, address = row[:2]
        result["name"] = names.get(f"{fc}/{address}", f"FC{fc:02d}/{address}")
        result["source"] = index["sources"][version]
        yield result


def scan_points(version):
    for row in inventory(version):
        yield (row["fc"], row["address"], row["name"], None, False, row["unit"] or "")


def detect_map(reader):
    version_points = [p for p in CATALOG if p[2] in {"software_major", "software_minor"}]
    version = [reader.sample(point) for point in version_points]
    if any(row["quality"] != "response_received" or row["value"] is None for row in version):
        raise ValueError("Firmware version unavailable. Select a documented map with --map-version.")
    major, minor = (int(row["value"]) for row in version)
    if major == 17 and minor >= 1:
        return "17.1"
    if major in {10, 12, 14}:
        return str(major)
    raise ValueError(f"No Mega register map for firmware {major}.{minor}. "
                     "Select a documented map with --map-version.")


def select(command):
    if command in {"discover", "info"}:
        return [p for p in CATALOG if p[2].startswith(("software_", "control_"))]
    if command == "alarms":
        return [p for p in CATALOG if p[2] in ALARMS]
    if command == "hgw":
        return [p for p in CATALOG if p[2].startswith("hot_gas") or "heater" in p[2]]
    if command == "settings":
        return [p for p in CATALOG if p[0] in (1, 3)]
    if command == "inverter":
        return [p for p in CATALOG if p[2] in FAST or p[2].startswith("compressor_")]
    if command == "refrigerant":
        return [p for p in CATALOG if p[0] == 4 and p[1] in (5, 7, 8, 9, 10, 11, 54, 315, 319, *range(122, 131))]
    if command == "energy":
        return [p for p in CATALOG if p[2].startswith("meter_") or p[2].endswith(("_hours", "_pump"))]
    if command == "live":
        return [p for p in CATALOG if p[2] in FAST]
    return CATALOG


def main():
    cli = parser()
    args = cli.parse_args()
    command = args.command
    if command == "catalog":
        needle = args.search.casefold()
        points = [row for row in inventory(args.version)
                  if needle in row["name"].casefold()
                  or needle in f'fc{row["fc"]:02d}/{row["address"]}']
        print(json.dumps(points, indent=2, ensure_ascii=False))
        return 0
    if command == "compare":
        old, new = (
            {(r["fc"], r["address"]): r for r in json.loads(p.read_text(encoding="utf-8"))}
            for p in (args.old, args.new)
        )
        changes = []
        for fc, address in sorted(old.keys() | new.keys()):
            before, after = old.get((fc, address), {}), new.get((fc, address), {})
            fields = ("raw", "value", "quality")
            if any(before.get(k) != after.get(k) for k in fields):
                changes.append({"fc": fc, "address": address, "before": before, "after": after})
        print(json.dumps(changes, indent=2))
        return 0
    if command in {"report", "dashboard", "export"}:
        if not args.db.is_file():
            cli.error("database file does not exist")
        with database(args.db) as db:
            if command != "export":
                report(db, args.event, args.output)
            else:
                rows = (dict(row) for row in samples(db, args.event))
                if args.format == "csv":
                    writer = csv.DictWriter(sys.stdout, COLUMNS)
                    writer.writeheader()
                    writer.writerows(rows)
                else:
                    print(json.dumps(list(rows), indent=2))
        return 0
    interval = getattr(args, "interval", 5)
    cycles = getattr(args, "cycles", 1)
    if not math.isfinite(interval) or interval < 5 or cycles < 0:
        cli.error("interval must be at least 5 seconds and cycles must be nonnegative")
    if command == "refrigerant":
        pressure = args.atmospheric_bar
        if pressure is not None and (not math.isfinite(pressure) or pressure <= 0):
            cli.error("atmospheric pressure must be positive and finite")
        if args.coolprop and pressure is None:
            cli.error("--coolprop requires --atmospheric-bar")
        if args.coolprop:
            try:
                import CoolProp
            except ImportError:
                cli.error("install CoolProp to request refrigerant states")
    reader = Reader(args.host, args.port, args.unit)
    try:
        if command == "record":
            if args.reports:
                args.reports.mkdir(parents=True, exist_ok=True)
            with database(args.db) as db:
                return record(reader, db, interval, cycles, args.reports)
        version = getattr(args, "map_version", None)
        if version == "auto":
            version = detect_map(reader)
        if version:
            points = [p for p in scan_points(version) if command != "settings" or p[0] in (1, 3)]
        else:
            points = select(command)
        cycle = 0
        while not cycles or cycle < cycles:
            start = time.monotonic()
            result = []
            for point in points:
                sample = reader.sample(point)
                result.append(sample)
                if sample["quality"] in {"transport_error", "access_denied"}:
                    print(json.dumps(result, indent=2))
                    return 1
            if command == "refrigerant":
                output = {"samples": result, "analysis": analyze(result, pressure)}
                if args.coolprop:
                    output["cycle"] = refrigerant_states(result, pressure)
            else:
                output = result
            print(json.dumps(output), flush=True)
            cycle += 1
            if not cycles or cycle < cycles:
                time.sleep(max(0, interval - (time.monotonic() - start)))
        return 0
    finally:
        reader.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except (ValueError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
