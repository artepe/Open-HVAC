"""Per-connection service visit. No controller I/O, storage or Home Assistant imports."""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from decimal import Decimal
import math
from secrets import token_urlsafe
import time

from .drivers import airfi
from .profiles import CONTROLLABLE, PROFILES, UDP_PORTS

MAX_POLL_AGE = 90
PREVIEW_SECONDS = 45
AIRFI_ALERTS = frozenset({
    "emergency", "frost_alarm", "fault", "fire", "damper_fault", "error_mask",
    "filter_alarm", "supply_pressure_alarm", "extract_pressure_alarm",
})


def is_alert(profile, point):
    """Only explicit fault indicators. A missing measurement is a separate condition."""
    if point.value is None:
        return False
    if profile == "airfi60":
        return point.key in AIRFI_ALERTS and bool(point.value)
    if profile == "f1345":
        return point.key == "45001" and point.value != 0
    if profile == "f1355":
        return point.key == "most_severe_alarm" and point.value != 0
    return (point.device_class == "problem" and bool(point.value)
            or (point.attributes or {}).get("active") is True)


def valid_number(number):
    return type(number) in (float, int) and abs(number) <= 2**53 - 1 and math.isfinite(number)


def accepts(setting, value):
    """The device driver remains the authority for encoding and write permissions."""
    if not valid_number(value) or not setting.minimum <= value <= setting.maximum:
        return False
    if setting.control == "select":
        return int(value) == value and str(int(value)) in (setting.choices or {})
    if setting.control == "switch":
        return value in (0, 1)
    if setting.control != "number" or setting.step <= 0:
        return False
    return (Decimal(str(value)) - Decimal(str(setting.minimum))) % Decimal(str(setting.step)) == 0


@dataclass(frozen=True)
class Preview:
    token: str
    owner: object
    title: str
    key: str
    expected: float
    target: float
    until: float


class Visit:
    """Lifetime follows one loaded entry. Replacing a map also replaces the visit."""

    def __init__(self):
        self.id = token_urlsafe(16)
        self.last_poll = None
        self.pending = None
        self.writing = False
        self.history = deque(maxlen=50)

    def observe(self, points, refreshed):
        """Only independent controller reads can settle a follow-up check."""
        now = time.monotonic()
        if self.pending:
            p = points.get(self.pending.key)
            if (self.last_poll is None or now - self.last_poll > MAX_POLL_AGE
                    or not p or p.value != self.pending.expected or not p.setting):
                self.pending = None
        self.last_poll = now
        for event in self.history:
            if event["followup"] != "waiting" or event["key"] not in refreshed:
                continue
            value = points[event["key"]].value
            if value is not None:
                event["followup"] = "matched" if value == event["requested"] else "different"

    def state(self, coordinator):
        if not coordinator.last_update_success:
            return "failed"
        if coordinator.connection["profile"] in UDP_PORTS:
            if not coordinator.data:
                return "waiting"
            # Receiver expires each register independently, including mixed packets.
            return "online" if any(p.value is not None for p in coordinator.data.values()) else "stale"
        if self.last_poll is None or time.monotonic() - self.last_poll > MAX_POLL_AGE:
            return "stale"
        return "online"

    def enabled(self, coordinator):
        return (coordinator.connection["profile"] in CONTROLLABLE
                and coordinator.connection.get("allow_writes") is True
                and coordinator.config_entry.options.get("allow_writes") is True)

    def restriction(self, coordinator):
        if self.writing:
            return "A change is in progress. Wait for readback."
        if coordinator.connection["profile"] == "airfi60":
            try:
                airfi.check_control({k: p.value for k, p in coordinator.data.items()})
            except (TypeError, KeyError):
                return "Wait for a complete Airfi reading"
            except ValueError as err:
                return str(err)
        return None

    def snapshot(self, coordinator):
        profile = coordinator.connection["profile"]
        state = self.state(coordinator)
        enabled = self.enabled(coordinator)
        points = []
        for p in (coordinator.data or {}).values():
            # Never present cached values from a failed poll as current.
            value = p.value if state == "online" else None
            control = asdict(p.setting) if p.setting and enabled else None
            points.append(dict(
                key=p.key, name=p.name, unit=p.unit, value=value,
                alert=value is not None and is_alert(profile, p),
                pending=value is not None and (p.attributes or {}).get("unacknowledged") is True,
                control=control,
            ))
        return dict(id=self.id, profile=profile, model=PROFILES[profile],
                    title=coordinator.config_entry.title, state=state,
                    age=None if self.last_poll is None else int(time.monotonic() - self.last_poll),
                    access="enabled" if enabled else "locked" if profile in CONTROLLABLE else "monitor",
                    restriction=self.restriction(coordinator) if state == "online" and enabled else None,
                    writing=self.writing, points=points, history=[item.copy() for item in self.history])

    def prepare(self, coordinator, owner, key, expected, target):
        point = (coordinator.data or {}).get(key)
        if (not self.enabled(coordinator) or self.state(coordinator) != "online"
                or self.restriction(coordinator) or point is None or point.setting is None or point.value != expected
                or not accepts(point.setting, expected) or not accepts(point.setting, target)
                or target == expected):
            raise ValueError("Check the current reading, permissions and allowed values")
        if point.setting.control != "number":
            target = int(target)
        self.pending = Preview(token_urlsafe(24), owner, coordinator.config_entry.title, key, expected, target,
                               time.monotonic() + PREVIEW_SECONDS)
        return {"token": self.pending.token, "seconds": PREVIEW_SECONDS}

    def expire(self, token):
        if self.pending and self.pending.token == token:
            self.pending = None

    def consume(self, coordinator, owner, token):
        preview = self.pending
        if not preview or preview.owner is not owner or preview.token != token:
            raise ValueError("Review this change again")
        self.pending = None  # Consume before any await, including a failed attempt.
        point = (coordinator.data or {}).get(preview.key)
        if (time.monotonic() >= preview.until or not self.enabled(coordinator)
                or coordinator.config_entry.title != preview.title
                or self.state(coordinator) != "online" or self.restriction(coordinator) or not point or not point.setting
                or point.value != preview.expected or not accepts(point.setting, preview.target)):
            raise ValueError("The preview expired or the device changed")
        return preview

    def record(self, key, before, requested, confirmed):
        for previous in reversed(self.history):
            if previous["key"] == key:
                if previous["followup"] == "waiting":
                    previous["followup"] = "superseded"
                break
        self.history.append(dict(at=int(time.time()), key=key, before=before,
                                 requested=requested, confirmed=confirmed,
                                 followup="waiting" if confirmed else "unconfirmed"))
