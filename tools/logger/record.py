"""Read-only polling. Temporary storage failures never trigger extra device reads."""
from __future__ import annotations

import math
import sqlite3
import sys
import time

from . import Point, Sample, with_differences
from .history import save
from .readers import read

BUFFER_LIMIT = 120


def now_ms():
    return time.time_ns() // 1_000_000


def poll(model: str, port: str) -> Sample:
    try:
        points = with_differences(read(model, port))
    except OSError:
        return Sample(now_ms(), model, {}, "connection_failed")
    except ValueError:
        return Sample(now_ms(), model, {}, "invalid_response")
    return Sample(now_ms(), model, points)


def collect(db, model, port, *, interval, count, keep_days, stop):
    """Stop waits are interruptible. Never replay a missed poll in a burst."""
    pending = []
    attempts = failures = 0

    def flush():
        try:
            save(db, pending, keep_days)
        except sqlite3.OperationalError:
            print(f"Storage unavailable. {len(pending)} cycles pending in memory.", file=sys.stderr)
            return
        if len(pending) > 1:
            print(f"Recovered {len(pending)} buffered cycles.", file=sys.stderr)
        pending.clear()

    while not stop.is_set() and (count is None or attempts < count):
        started = time.monotonic()
        if len(pending) < BUFFER_LIMIT:
            sample = poll(model, port)
            attempts += 1
            if sample.error:
                failures += 1
                print(f"Poll {attempts}: {sample.error}", file=sys.stderr)
            pending.append(sample)
        elif len(pending) == BUFFER_LIMIT:
            print("Buffer full. Pausing reads until storage recovers.", file=sys.stderr)
            pending.append(Sample(now_ms(), model, {}, "storage_paused"))
        flush()
        if count is not None and attempts == count:
            break
        elapsed = time.monotonic() - started
        stop.wait(interval - (elapsed % interval))

    if pending:
        flush()
        if pending:
            raise OSError(f"Could not persist {len(pending)} buffered cycles before exit")
    print(f"Saved {attempts} polls including {failures} read failures.")
    return 1 if failures else 0


def example() -> list[Sample]:
    """One simulated day, including one sensor fault and a communication gap."""
    samples = []
    for i in range(288):
        at = 1_767_225_600_000 + i * 300_000
        if 110 <= i < 114:
            samples.append(Sample(at, "demo", {}, "connection_failed"))
            continue
        angle = math.tau * i / 288
        outdoor = -4 - 5 * math.cos(angle - 0.8)
        target = 42 - 0.7 * outdoor
        supply = target + 1.1 * math.sin(angle * 10) + 0.5 * math.cos(angle)
        points = {
            "outdoor": Point(round(outdoor, 1), "°C"),
            "l1_target": Point(round(target, 1), "°C"),
            "l1_supply": Point(round(supply, 1), "°C") if i != 211
                         else Point(None, "°C", "sensor_fault_marker"),
            "l1_valve_command": Point(round(40 - 2 * outdoor + 4 * math.sin(angle * 10)), "%"),
        }
        samples.append(Sample(at, "demo", with_differences(points)))
    return samples
