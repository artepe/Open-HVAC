"""Fictional FX register words and observations. No device or site configuration."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from custom_components.ouman_ouflex.pointmap import Point, decode
from tools.fidelix import alarm_state
from tools.fidelix.observations import Sample, compare_return
from tools.fidelix.values import ValueFormat

CHECKS = [
    ("INT", 0, [0xffff], -1),
    ("WORD", 0, [0xffff], 65535),
    ("DINT", 0, [0xfffe, 0xffff], -65537),
    ("DWORD", 0, [2, 1], 131073),
    ("REAL", 100, [0, 34567], 345.67),
    ("REAL", 10, [65535, 65413], -12.3),
    ("REAL", 1, [1, 3], 65539),
    ("REAL", 1000, [0, 17237], 17.237),
    ("REAL", 10000, [0, 9999], 0.9999),
    ("REAL", 20, [0, 15], 0.75),
    ("REAL", 0, [0x41ac, 0], 21.5),
    ("INT", 0, [0x8000], -32768),
    ("DINT", 0, [0x8000, 0], -2147483648),
    ("DWORD", 0, [0xffff, 0xffff], 4294967295),
    ("REAL", 32767, [0, 32767], 1),
]


@pytest.mark.parametrize("kind,multiplier,words,expected", CHECKS)
def test_values_and_read_only_point_formats(kind, multiplier, words, expected):
    fmt = ValueFormat(kind, multiplier)
    assert fmt.width == len(words)
    assert fmt.decode(words) == expected
    fields = fmt.open_hvac_format()
    if kind == "REAL" and multiplier in (0, 20, 32767):
        assert fields is None
    else:
        point = Point("sample", "Offline", 0, 0, **fields)
        assert point.access == "R" and point.entity == "sensor"
        assert point.count == len(words)
        assert decode(words, point) == expected


@pytest.mark.parametrize("words", [
    None, [], [0], [1, 2, 3], [1, -1], [True, 1], [0, 65536], [0, 1.0], b"12",
    [0x7f80, 0], [0xff80, 0], [0x7fc0, 0],
])
def test_bad_words_and_nonfinite_floats(words):
    with pytest.raises(ValueError):
        ValueFormat("REAL").decode(words)


@pytest.mark.parametrize("kind,multiplier", [
    ("BOOL", 0), (None, 0), ("WORD", 1), ("REAL", -1), ("REAL", 1.5), ("REAL", 32768), ("REAL", True),
])
def test_unknown_format(kind, multiplier):
    with pytest.raises(ValueError):
        ValueFormat(kind, multiplier)


START = datetime(2000, 1, 1, tzinfo=timezone.utc)
BEFORE = Sample("X", Decimal("21.0"), alarm_state(False, 1)["mode"], START)
TARGET = Decimal("21.1")
DURING = Sample("X", TARGET, "manual", START + timedelta(seconds=1))
AFTER = replace(BEFORE, timestamp=START + timedelta(seconds=2))


@pytest.mark.parametrize("after,result", [
    (AFTER, "observations_match"),
    (replace(AFTER, mode="manual"), "control_mode_changed"),
    (replace(AFTER, mode="auto"), "control_mode_changed"),
    (replace(AFTER, value=TARGET), "value_changed"),
    (replace(AFTER, timestamp=START), "stale_or_unordered"),
    (replace(AFTER, timestamp=DURING.timestamp), "stale_or_unordered"),
    (replace(AFTER, timestamp=START.replace(tzinfo=None)), "invalid_sample"),
    (replace(AFTER, valid=False), "invalid_sample"),
    (replace(AFTER, value=Decimal("NaN")), "invalid_sample"),
    (replace(AFTER, mode="unknown"), "invalid_sample"),
    (replace(AFTER, point="  "), "invalid_sample"),
    (replace(AFTER, point="Y"), "different_points"),
    (None, "invalid_sample"),
])
def test_return_checks_the_same_point_value_and_mode(after, result):
    assert compare_return(BEFORE, DURING, after, TARGET) == result


def test_change_must_be_observed():
    for value in (BEFORE.value, Decimal("Infinity"), 21.1):
        assert compare_return(BEFORE, DURING, AFTER, value) == "invalid_target"
    missed = replace(DURING, value=BEFORE.value)
    assert compare_return(BEFORE, missed, AFTER, TARGET) == "change_unconfirmed"


def test_repeated_hour_checks_elapsed_time():
    local = ZoneInfo("Europe/Helsinki")
    first = datetime(2024, 10, 27, 3, 59, tzinfo=local)
    second = first.replace(minute=0, fold=1)
    third = second.replace(minute=1)
    samples = (replace(BEFORE, timestamp=first), replace(DURING, timestamp=second),
               replace(AFTER, timestamp=third))
    assert compare_return(*samples, TARGET) == "observations_match"
