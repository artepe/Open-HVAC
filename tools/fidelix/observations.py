"""Compare dated point observations offline. No I/O, no control commands.

The result describes observations only. It cannot authorize control or
guarantee that a real actuator returned to a particular physical state.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from . import MODES


@dataclass(frozen=True)
class Sample:
    point: str
    value: Decimal
    mode: str
    timestamp: datetime
    valid: bool = True


def compare_return(before, during, after, requested):
    """Compare one numeric laboratory point in three successive snapshots."""
    samples = (before, during, after)
    for sample in samples:
        if (not isinstance(sample, Sample) or sample.valid is not True or
                not isinstance(sample.point, str) or not sample.point.strip() or
                not isinstance(sample.value, Decimal) or not sample.value.is_finite()
                or not isinstance(sample.mode, str) or sample.mode.lower() not in MODES.values()
                or not isinstance(sample.timestamp, datetime)
                or sample.timestamp.utcoffset() is None):
            return "invalid_sample"
    if len({s.point for s in samples}) != 1:
        return "different_points"
    # Compare instants even across a repeated hour at the end of daylight saving.
    start, middle, end = (s.timestamp.astimezone(timezone.utc) for s in samples)
    if not start < middle < end:
        return "stale_or_unordered"
    if not isinstance(requested, Decimal) or not requested.is_finite() or requested == before.value:
        return "invalid_target"
    if during.value != requested:
        return "change_unconfirmed"
    if after.mode.lower() != before.mode.lower():
        return "control_mode_changed"
    if after.value != before.value:
        return "value_changed"
    return "observations_match"
