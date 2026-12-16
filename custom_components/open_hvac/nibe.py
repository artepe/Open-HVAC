"""Receive telemetry from one configured source. Never transmit to the pump."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import math
import time

from .drivers.f1345_points import FIELDS
from .profiles import Point

STALE_SECONDS = 60
CLOCK_SKEW_SECONDS = 5


def decode_f1345(packet):
    doc = json.loads(packet)
    if not isinstance(doc, dict) or doc.get("model") != "F1345":
        raise ValueError("Unexpected relay model")
    sent = doc.get("time")
    if type(sent) not in (int, float):
        raise ValueError("Invalid relay timestamp")
    age = time.time() - sent
    if not -CLOCK_SKEW_SECONDS <= age < STALE_SECONDS:
        raise ValueError("Invalid relay timestamp")
    values = doc.get("values")
    if not isinstance(values, dict):
        raise ValueError("Missing values")
    points = []
    for register, (name, unit) in FIELDS.items():
        key = str(register)
        if key not in values:
            continue
        value = values[key]
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError("Invalid reading")
        points.append(Point(key, name, value, unit))
    return sent, max(0, age), points


class Receiver(asyncio.DatagramProtocol):
    def __init__(self, data, update):
        self.sender = data["host"]
        self.update = update
        self.decoder = None
        self.points = {}
        self.seen = {}
        self.last_sent = {}
        if data["profile"] == "f1355":
            # Module initialization reads registers.json. Construct in the executor.
            from .drivers.nibe_live import NibeF1355
            self.decoder = NibeF1355(data.get("assume_f1355", False))

    def datagram_received(self, packet, addr):
        if addr[0] != self.sender or len(packet) > 4096:
            return
        sent, age = None, 0
        try:
            if self.decoder is None:
                sent, age, points = decode_f1345(packet)
            else:
                points = [
                    Point(p["key"], p["label"], p["value"], p.get("unit"),
                          p["entity_type"] == "binary_sensor", p.get("device_class"),
                          p.get("state_class"))
                    for p in self.decoder.decode(packet)
                ]
        except RuntimeError:
            # Positive identification of another model cancels manual assumption too.
            self.decoder.model = None
            self.expire(force=True)
            return
        except (ValueError, RecursionError, OverflowError):
            return
        # A partial packet can be newer for one register and older for another.
        # Keep the source ordering even after expiry. Only the local timer uses
        # monotonic time, with transit delay deducted from the remaining lifetime.
        measured = time.monotonic() - age
        changed = False
        for point in points:
            if sent is not None:
                if point.key in self.last_sent and sent <= self.last_sent[point.key]:
                    continue
                self.last_sent[point.key] = sent
            self.points[point.key] = point
            self.seen[point.key] = measured
            changed = True
        if changed:
            self.update(self.points.copy())

    def expire(self, _now=None, *, force=False):
        now = time.monotonic()
        stale = [k for k, seen in self.seen.items() if force or now - seen >= STALE_SECONDS]
        for key in stale:
            self.points[key] = replace(self.points[key], value=None)
            del self.seen[key]
        if stale:
            self.update(self.points.copy())
