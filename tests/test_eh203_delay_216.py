"""Reproduce the delay comparison using only anonymized EH-203 2.16 readings."""
import csv
from math import copysign, exp, floor, log
from pathlib import Path

from tools.eh203_calculation_216 import estimate_curve

DATA = Path(__file__).resolve().parents[1] / "docs" / "ouman" / "eh203" / "2.16"
CURVES = {
    "l1": [(-20, 75), (0, 45), (20, 25)],
    "l2": [(-20, 84), (0, 42), (20, 20)],
}


def table(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return [{k: int(v) for k, v in row.items()} for row in csv.DictReader(stream)]


def runs():
    return table("delay-runs-20261230.csv")


def minutes():
    # The latest reply at each nominal boundary is in the last run started by then.
    series = runs()
    return [next(r for r in reversed(series) if r["first_rx_ms"] <= 60000 * n)
            for n in range(1, 33)]


def nearest(x):
    return int(copysign(floor(abs(x) + 0.5), x))


def delay(circuit, x):
    # Both segments have exactly representable slopes in tenths of a degree.
    cold, middle, warm = (p[1] for p in CURVES[circuit])
    drop = cold - middle if x <= 0 else middle - warm
    return nearest(((middle - cold) * 20 - drop * x) / 20)


def inferred(row, circuit):
    # Infer from one circuit alone so the other can check the result.
    x, = [v for v in range(-20, 11) if delay(circuit, v) == row[circuit + "_delay"]]
    return x


def test_delay_pair_and_rounding_order():
    series = minutes()
    assert all((r["l1_curve"], r["l2_curve"]) == (75, 84) for r in series)
    for channel, expected_misses in (("l1", 12), ("l2", 5)):
        misses = []
        for n, r in enumerate(series, 1):
            x = inferred(r, "l1")
            assert x == inferred(r, "l2")
            raw = r[channel + "_delay"] + r[channel + "_curve"]
            direct = estimate_curve(CURVES[channel], x)
            if raw != direct:
                assert direct == raw + 1
                assert raw not in {estimate_curve(CURVES[channel], t) for t in range(-20, 11)}
                misses.append(n)
        assert len(misses) == expected_misses
    assert inferred(series[9], "l1") == -5
    assert [series[9][c + "_delay"] for c in CURVES] == [-23, -32]
    assert [series[9][c + "_target"] for c in CURVES] == [56, 56]


def test_elapsed_windows_and_limit_only_changes():
    series = runs()
    assert (len(series), sum(r["reads"] for r in series)) == (31, 361)
    assert all(r["first_tx_ms"] < r["first_rx_ms"] < r["last_tx_ms"] < r["last_rx_ms"]
               for r in series)
    bounds = []
    only_limits = []
    for before, after in zip(series, series[1:]):
        assert before["last_rx_ms"] < after["first_tx_ms"]
        changes = {k for k in before if k.startswith(("l1_", "l2_")) and before[k] != after[k]}
        assert changes
        if changes <= {"l1_high", "l2_high"}:
            only_limits.append((before["l1_high"], after["l1_high"],
                                before["l2_high"], after["l2_high"]))
        if before["l1_curve"] == 75 and after["l1_room"] != 74:
            # Associate each change with the nearest nominal minute.
            m = round(after["first_rx_ms"] / 60000)
            bounds.append((before["last_tx_ms"] - 60000 * m, after["first_rx_ms"] - 60000 * m))
    assert only_limits == [(0, 0, 0, -1), (-7, -8, -13, -14)]
    assert len(bounds) == 28
    assert max(lo for lo, hi in bounds) == -11550
    assert min(hi for lo, hi in bounds) == -11511


def test_exponential_step_fit_is_not_unique():
    xs = [inferred(r, "l1") for r in minutes()]

    def fit(tau, tenths):
        values = [-20 + 30 * exp(-n / tau) for n in range(1, 33)]
        return [nearest(nearest(x * 10) / 10 if tenths else x) for x in values]

    assert [n for n, pair in enumerate(zip(xs, fit(15, True)), 1) if pair[0] != pair[1]] == [32]
    assert fit(14.93, True) == fit(14.98, True) == xs

    # Invert x = -20 + 30 exp(-n / tau) at each rounding boundary.
    def bounds(tenths):
        low, high = [], []
        for n, x in enumerate(xs, 1):
            a, b = x - 0.5, x + 0.5
            if tenths:
                a += 0.05 if x <= 0 else -0.05
                b += 0.05 if x < 0 else -0.05
            low.append(n / log(30 / (20 + a)))
            high.append(n / log(30 / (20 + b)))
        return round(max(low), 5), round(min(high), 5)

    assert bounds(False) == (15.0085, 14.89457)
    assert bounds(True) == (14.92138, 14.99356)


def test_december_30_sessions_and_lags():
    blocks = table("reads-20261230.csv")
    assert len(blocks) == 66 and sum(r["bytes"] for r in blocks) == 856
    assert sum(r["total"] for r in blocks) == 1755
    control = [r for r in blocks if r["control"]]
    assert len(control) == 26 and sum(r["bytes"] for r in control) == 549
    assert {r["id"] for r in blocks if r["distinct"] > 1} == {2, 3, 15, 36, 38}
    assert all(r["total"] == sum(r[c] for c in ("identity", "start", "study", "second", "end"))
               for r in blocks)
    windows = table("room-transitions-20261230.csv")
    assert [r["offset"] for r in windows] == [1, 14, 1, 14, 16, 26]
    intervals = [(b["old_tx_ms"] - a["new_rx_ms"], b["new_rx_ms"] - a["old_tx_ms"])
                 for a, b in zip(windows[::2], windows[1::2])]
    assert intervals == [(134855, 145130), (124861, 134409), (265423, 270519)]
    _, (lo, hi), (lo2, hi2) = intervals
    assert max(lo2, 2 * lo) <= min(hi2, 2 * hi)
    # Even the latest L2 room transition predicted by A+5D precedes the measured window.
    assert windows[2]["old_tx_ms"] + 5 * hi < windows[4]["old_tx_ms"]
    series = table("room-states-20261230.csv")
    assert sum(r["reads"] for r in series if r["session"] == 2) == 439
    assert [r["reads"] for r in series if r["l1_residual"] or r["l2_residual"]] == [28, 28, 111]
    for r in series:
        for circuit, curve in (("l1", 65), ("l2", 42)):
            assert r[circuit+"_residual"] == r[circuit+"_target"] - curve - r[circuit+"_room"]


def test_repeated_seconds_before_minute_boundary():
    rows = table("clock-20261230.csv")
    assert len(rows) == 600
    assert [(r["id"], r["minute"]) for r in rows if r["second"] == 60] == [(2, 3), (3, 5)]
    for series, ties in ((rows, 96), ([r for r in rows if r["id"] == 2], 2)):
        pairs = list(zip(series, series[1:]))
        assert all(a["rx_ms"] < b["rx_ms"] for a, b in pairs)
        boundaries = [b["rx_ms"] for a, b in pairs if a["minute"] != b["minute"]]
        assert len(boundaries) == 10
        falls = [(a["minute"], a["second"] - b["second"]) for a, b in pairs
                 if a["minute"] == b["minute"] and a["second"] > b["second"]]
        assert [m for m, delta in falls] == list(range(10))
        assert all(1 <= delta <= 3 for m, delta in falls)
        assert sum(a["minute"] == b["minute"] and a["second"] == b["second"] for a, b in pairs) == ties
