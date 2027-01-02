"""One reading cycle from a local controller. No hardware dependencies here."""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Point:
    value: float | int | bool | None
    unit: str = ""
    quality: str = "ok"

    def __post_init__(self):
        if self.value is not None and not math.isfinite(self.value):
            raise ValueError("Non-finite measurement")


@dataclass(frozen=True)
class Sample:
    at: int  # UTC, milliseconds since the Unix epoch
    source: str
    points: dict[str, Point]
    error: str = ""


# Use only values in this poll. In particular, never subtract a room target
# from supply water or carry the last known temperature across a failure.
DIFFERENCES = {
    "l1_deviation": ("l1_supply", "l1_target"),
    "l2_deviation": ("l2_supply", "l2_target"),
    "dhw_delta": ("dhw_supply", "dhw_return"),
    "tank_delta": ("tank_top", "tank_bottom"),
}


def with_differences(points: dict[str, Point]) -> dict[str, Point]:
    result = points.copy()
    for key, (first, second) in DIFFERENCES.items():
        if first not in points or second not in points:
            continue
        a, b = points[first], points[second]
        if (a.unit == b.unit == "°C" and type(a.value) in (float, int)
                and type(b.value) in (float, int)):
            result[key] = Point(round(a.value - b.value, 3), "K", "derived")
        else:
            result[key] = Point(None, "K", "missing_input")
    return result
