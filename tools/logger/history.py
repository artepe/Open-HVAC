"""Private, single-controller history. A transaction covers whole reading cycles."""
from __future__ import annotations

from contextlib import closing, contextmanager
import csv
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
import sqlite3

from . import Point, Sample


SCHEMA = """
CREATE TABLE logger (version INTEGER NOT NULL, source TEXT NOT NULL);
CREATE TABLE polls (
    id INTEGER PRIMARY KEY,
    at_ms INTEGER NOT NULL,
    error TEXT NOT NULL
);
CREATE INDEX polls_time ON polls(at_ms);
CREATE TABLE readings (
    poll_id INTEGER REFERENCES polls(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL,
    unit TEXT NOT NULL,
    quality TEXT NOT NULL,
    PRIMARY KEY (poll_id, name)
) WITHOUT ROWID;
"""


@contextmanager
def database(path: Path, source: str | None = None, *, timeout=2.0):
    """Omit source to open an existing recording strictly read-only."""
    if path.suffix != ".sqlite" or path.is_symlink():
        raise ValueError("Choose a local .sqlite file, not a symlink")
    new = source is not None and not path.exists()
    if new:
        path.touch(mode=0o600, exist_ok=False)
    mode = "ro" if source is None else "rw"
    url = path.resolve().as_uri() + "?mode=" + mode
    with closing(sqlite3.connect(url, uri=True, timeout=timeout)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        if new:
            with db:
                db.executescript("BEGIN;\n" + SCHEMA)
                db.execute("INSERT INTO logger VALUES (1, ?)", (source,))
        metadata = db.execute("SELECT version, source FROM logger").fetchall()
        if len(metadata) != 1 or metadata[0][0] != 1:
            raise ValueError("Unsupported recording format")
        if source is not None:
            if source != metadata[0][1] or (source == "demo" and not new):
                raise ValueError("Select a new recording for a different controller or demo")
            db.execute("PRAGMA journal_mode = WAL")
        yield db


def save(db, samples: list[Sample], keep_days: int | None = None):
    with db:
        source = db.execute("SELECT source FROM logger").fetchone()[0]
        if any(sample.source != source for sample in samples):
            raise ValueError("Recording and sample profiles must match")
        for sample in samples:
            poll = db.execute("INSERT INTO polls (at_ms, error) VALUES (?, ?)",
                              (sample.at, sample.error)).lastrowid
            db.executemany("INSERT INTO readings VALUES (?, ?, ?, ?, ?)", (
                (poll, name, point.value, point.unit, point.quality)
                for name, point in sample.points.items()
            ))
        if keep_days is not None and samples:
            cutoff = samples[-1].at - keep_days * 86_400_000
            db.execute("DELETE FROM polls WHERE at_ms < ?", (cutoff,))


def history(db, start: int = 0, end: int = 2**63 - 1):
    """Stream [start, end) in UTC order, including polls with no points."""
    source = db.execute("SELECT source FROM logger").fetchone()[0]
    rows = db.execute("""
        SELECT p.id, p.at_ms, p.error, r.name, r.value, r.unit, r.quality
        FROM polls AS p LEFT JOIN readings AS r ON p.id = r.poll_id
        WHERE p.at_ms >= ? AND p.at_ms < ?
        ORDER BY p.at_ms, p.id, r.name
    """, (start, end))
    for (_, at, error), group in groupby(rows, key=lambda row: row[:3]):
        points = {name: Point(value, unit, quality) for _, _, _, name, value, unit, quality in group
                  if name is not None}
        yield Sample(at, source, points, error)


def export_csv(samples, output):
    writer = csv.writer(output)
    writer.writerow(("time_utc", "source", "point", "value", "unit", "quality", "error"))
    for sample in samples:
        stamp = datetime.fromtimestamp(sample.at / 1000, timezone.utc).isoformat(timespec="milliseconds")
        if sample.error:
            writer.writerow((stamp, sample.source, "", "", "", "", sample.error))
        for name, point in sample.points.items():
            writer.writerow((stamp, sample.source, name, point.value, point.unit, point.quality, ""))
