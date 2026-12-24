"""Paced reads, the SQLite recording and the reports."""
import re
import socket
import sqlite3
import time
from collections import deque
from datetime import datetime
from html import escape
from itertools import islice

from .modbus import ModbusError, read
from .points import DEMANDS, FAST, POINTS

COLUMNS = ("time", "fc", "address", "name", "raw", "value", "unit", "status", "latency_ms")
LOST, BLOCKED = "connection_lost", "connection_blocked"
BLOCKED_HELP = ("The operating system blocked the connection. "
                "On macOS, allow Local Network access for the terminal.")
GAP = 0.2  # Seconds of silence between requests
BEFORE, AFTER = 1800, 900  # Seconds that an event report covers


class Reader:
    """One connection that reads one point at a time."""

    def __init__(self, host, port=502, unit=1):
        self.target, self.unit = (host, port), unit
        self.sock = self.error = None
        self.transaction = self.ready = 0

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def request(self, point):
        count = 2 if point.kind in ("u32", "u32le") else 1
        for new in self.sock is None, True:
            if self.sock is None:
                self.sock = socket.create_connection(self.target, timeout=3)
            self.transaction = (self.transaction + 1) % 65536
            try:
                return read(self.sock, self.unit, self.transaction, point.fc, point.address, count)
            except ConnectionError:  # The pump may close a quiet connection: open it once more
                self.close()
                if new:
                    raise

    def wait(self):
        """Keep the gap after the previous request."""
        time.sleep(max(0, self.ready - time.monotonic()))

    def sample(self, point):
        """Read a point. A failure is a sample too, with its status and no value."""
        self.wait()
        stamp, start = time.time(), time.monotonic()
        raw = value = None
        try:
            words = self.request(point)
            raw = ":".join(f"{word:04x}" for word in words)
            value, status = point.decode(words), "ok"
        except ModbusError as error:
            status = str(error)
        except OSError as error:
            self.close()
            self.error = error
            status = BLOCKED if isinstance(error, PermissionError) else LOST
        self.ready = time.monotonic() + GAP
        return dict(zip(COLUMNS, (stamp, point.fc, point.address, point.name, raw, value,
                                  point.unit, status, round((time.monotonic() - start) * 1000, 1))))

    def ask(self, point):
        """Read a point, or raise an error with advice when there is no connection."""
        sample = self.sample(point)
        if sample["status"] == BLOCKED:
            raise ConnectionError(BLOCKED_HELP)
        if sample["status"] == LOST:
            raise ConnectionError(
                "No connection to {}:{} ({}). Check the address, and that Modbus TCP is on in the "
                "pump's BMS menu.".format(*self.target, self.error))
        return sample


def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")  # Reading the file must not stop the recorder
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
            time REAL, fc INTEGER, address INTEGER, name TEXT, raw TEXT,
            value REAL, unit TEXT, status TEXT, latency_ms REAL
        );
        CREATE INDEX IF NOT EXISTS sample_time ON samples(time);
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, time REAL, name TEXT, began REAL, until REAL
        );
    """)
    return db


def save(db, batch, active):
    """Store the readings of one round. Return the events that began, as (id, name).

    `active` holds the names of the alarms that are on, and of a lost connection. The alarm may
    have begun before the other readings of the same round, so an event also has the time when
    the round began.
    """
    events, began = [], batch[0][1]["time"]
    with db:
        for point, sample in batch:
            db.execute("INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       [sample[column] for column in COLUMNS])
            states = {LOST: sample["status"] == LOST}
            if point.kind == "alarm" and sample["value"] is not None:
                states[point.name] = sample["value"] == 1
            for name, on in states.items():
                if not on:
                    active.discard(name)
                elif name not in active:
                    active.add(name)
                    # An alarm that comes and goes makes one event per window
                    if not db.execute("SELECT 1 FROM events WHERE name=? AND until>?",
                                      (name, sample["time"])).fetchone():
                        new = db.execute(
                            "INSERT INTO events(time, name, began, until) VALUES (?, ?, ?, ?)",
                            (sample["time"], name, began, sample["time"] + AFTER))
                        events.append((new.lastrowid, name))
    return events


def record(reader, db, points, reports, interval=5, rounds=0, log=print):
    """Poll until interrupted, or for a number of rounds. Return False if the system blocks it."""
    fast = [p for p in points if p.name in FAST]
    turns = deque(p for p in points if p.name not in FAST)
    active, urgent, failures, done = set(), 0, 0, 0
    while True:
        start, batch = time.monotonic(), []
        extra = min(urgent, 8) or 2
        for point in [*fast, *islice(turns, extra)]:
            sample = reader.sample(point)
            batch.append((point, sample))
            if sample["status"] in (LOST, BLOCKED):
                break
        else:
            turns.rotate(-extra)
            urgent = max(0, urgent - extra)
        was_lost = LOST in active
        for event, name in save(db, batch, active):
            log(f"Event {event}: {label(name)}" + (f" ({reader.error})" if name == LOST else ""))
            if name == "sum_alarm":  # Find the cause: read the other alarm inputs first
                turns = deque(sorted(turns, key=lambda p: "alarm" not in p.name))
                urgent = sum("alarm" in p.name for p in turns)
        if sample["status"] == BLOCKED:
            log(BLOCKED_HELP)
            return False
        if was_lost and LOST not in active:
            log("Connected again")
        failures = failures + 1 if LOST in active else 0
        ended = db.execute("SELECT id FROM events WHERE until<=?", (time.time(),)).fetchall()
        for event, in ended:
            path = reports / f"event-{event}.html"
            if not path.exists():
                reports.mkdir(parents=True, exist_ok=True)
                report(db, path, event)
                log(f"Event {event}: report saved to {path}")
        done += 1
        if done == rounds:
            return True
        pause = max(interval, min(60, interval * 2 ** min(failures, 5)))
        time.sleep(max(0, pause - (time.monotonic() - start)))


def find_event(db, number):
    event = db.execute("SELECT * FROM events WHERE id=?", (number,)).fetchone()
    if event is None:
        raise ValueError(f"There is no event {number} in this recording")
    return event


def readings(db, event=None):
    """Stored rows of the whole recording or of one event window, oldest first."""
    if event is None:
        return db.execute("SELECT * FROM samples ORDER BY rowid")
    return db.execute("SELECT * FROM samples WHERE time BETWEEN ? AND ? ORDER BY rowid",
                      (event["time"] - BEFORE, event["until"]))


def label(name):
    """The name of a point as text, with its abbreviations in capitals."""
    words = name.replace("rpm", "speed").replace("_", " ")
    words = re.sub(r"\b(l\d|[pid]|wcs|twc|(?<=class )[a-e])\b", lambda m: m[0].upper(), words)
    return words[0].upper() + words[1:]


def number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def describe(row):
    """The value of a sample as text, or why there is none."""
    if row["value"] is None:
        return row["status"].replace("_", " ")
    if row["name"] == "demand" and row["value"] in DEMANDS:
        return DEMANDS[row["value"]]
    return number(row["value"])


def clock(stamp, form="%Y-%m-%d %H:%M:%S"):
    return datetime.fromtimestamp(stamp).strftime(form)


def chart(name, unit, columns, times):
    """SVG with the lowest and highest value in every pixel column."""
    low = min(least for least, _ in columns.values())
    high = max(most for _, most in columns.values())
    span = f"{number(low)}–{number(high)}" if high > low else number(low)

    def y(value):
        return 95 - 80 * (value - low) / (high - low or 1)

    marks = "".join(f"M{x} {y(least) + 1.5:.1f}V{y(most) - 1.5:.1f}"
                    for x, (least, most) in sorted(columns.items()))
    texts = "".join(f'<text x="{x}" y="118" text-anchor="{anchor}">{clock(stamp, form)}</text>'
                    for x, anchor, stamp, form in times)
    event = '<path class="event" d="M400 5V103"/>' if len(times) == 3 else ""
    return (f"<figure><figcaption><b>{escape(label(name))}</b> {span} {escape(unit)}</figcaption>"
            f'<svg viewBox="0 0 600 122">{event}<path d="{marks}"/>{texts}</svg></figure>')


def report(db, path, event_id=None):
    """Write one event, or the whole recording, as an HTML page."""
    event = None if event_id is None else find_event(db, event_id)
    if event:
        start, end = event["time"] - BEFORE, event["until"]
        times = ((0, "start", start, "%H:%M"), (400, "middle", event["time"], "%H:%M:%S"),
                 (600, "end", end, "%H:%M"))
    else:
        start, end = db.execute("SELECT MIN(time), MAX(time) FROM samples").fetchone()
        if start is None:
            raise ValueError("The recording is empty")
        times = (0, "start", start, "%Y-%m-%d %H:%M"), (600, "end", end, "%Y-%m-%d %H:%M")
    last, first, alarms, trends, units = {}, {}, {}, {}, {}
    for row in readings(db, event):
        name = row["name"]
        if event is None or row["time"] < event["began"]:
            if row["status"] == "ok" or name not in last:
                last[name] = row  # The last good reading before the event
        elif row["time"] >= event["time"] and (name not in first or first[name]["value"] is None):
            first[name] = row  # The first good reading after it
        if row["value"] is None:
            continue
        if row["value"] == 1 and row["fc"] == 2 and "alarm" in name:
            alarms.setdefault(name, row["time"])
        if name in FAST:
            units[name] = row["unit"]
            x = int(600 * (row["time"] - start) / (end - start or 1))
            least, most = trends.setdefault(name, {}).get(x, (row["value"], row["value"]))
            trends[name][x] = min(least, row["value"]), max(most, row["value"])

    def cell(row):
        if row is None:
            return "<td>"
        return f"<td>{escape(describe(row))} <small>{clock(row['time'], '%H:%M:%S')}</small>"

    order = {point.name: i for i, point in enumerate(POINTS)}
    names = sorted(dict.fromkeys([*last, *first]), key=lambda name: order.get(name, len(order)))
    table = []
    for name in names:
        row = last.get(name) or first[name]
        table.append(f"<tr><td>{escape(label(name))}" + cell(last.get(name))
                     + (cell(first.get(name)) if event else "") + f"<td>{escape(row['unit'])}"
                     + f"<td>FC{row['fc']:02d}/{row['address']}")
    if event:
        title = label(event["name"])
        about = (f"{clock(event['time'])}. The page covers {BEFORE // 60} minutes before "
                 f"and {AFTER // 60} minutes after the event.")
        if time.time() < end:
            about += " It was made before that time had passed."
    else:
        title = "Recording"
        about = f"{clock(start)} – {clock(end)}"
        rows = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        about += f", {len(rows)} event{'' if len(rows) == 1 else 's'}."
    listed = "".join(f"<li>{escape(label(name))} <small>{clock(stamp)}</small>"
                     for name, stamp in alarms.items()) or "<li>None"
    heads = "<th>Before<th>After" if event else "<th>Latest"
    page = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Thermia: {escape(title)}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1d2b33}}
h1{{margin:0}} h2{{margin:2rem 0 .5rem;font-size:1.2rem}} small,figcaption,.note{{color:#566873}}
.charts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:1rem 2rem}}
figure{{margin:0;break-inside:avoid}} figcaption b{{color:#1d2b33}}
svg{{width:100%;background:#f2f6f7;border-radius:4px}} svg text{{font-size:13px;fill:#566873}}
svg path{{stroke:#0b6e8f;stroke-width:2.5;fill:none}} svg .event{{stroke:#d9480f;stroke-width:1.5}}
.table{{overflow-x:auto}} table{{border-collapse:collapse;width:100%}}
th,td{{text-align:left;padding:.25rem .75rem .25rem 0}} tr{{border-bottom:1px solid #d8e0e4}}
</style>
<h1>{escape(title)}</h1><p>{about}</p>
<h2>Alarms seen</h2><ul>{listed}</ul>
<h2>Every round</h2><div class="charts">
{''.join(chart(name, units[name], trends[name], times) for name in names if name in trends)}</div>
<h2>All readings</h2>
<div class="table"><table><tr><th>Reading{heads}<th>Unit<th>Register
{chr(10).join(table)}</table></div>
<p class="note">Values are as the pump reported them. A value alone does not prove that the sensor
is installed or correct.</p></html>
"""
    path.write_text(page, encoding="utf-8")
