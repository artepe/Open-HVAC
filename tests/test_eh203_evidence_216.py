"""Cross-check the published EH-203 2.16 evidence without raw serial logs."""

import csv
from fractions import Fraction
from pathlib import Path
import unittest

from tools.eh203_calculation_216 import estimate_at_zero


ROOT = Path(__file__).resolve().parents[1] / "docs" / "ouman" / "eh203"


def table(name):
    with (ROOT / "2.16" / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def total(rows, key):
    return sum(int(row[key]) for row in rows)


class TestEvidence216(unittest.TestCase):
    def test_accounting(self):
        runs = table("sessions.csv")
        blocks = table("blocks.csv")
        self.assertEqual(len(runs), 25)
        self.assertEqual(len({r["id"] for r in blocks}), 71)
        self.assertEqual(total(blocks, "payload_bytes"), 1253)
        settings = [r for r in blocks if int(r["setting_comparison"])]
        self.assertEqual((len(settings), total(settings, "payload_bytes")), (16, 496))
        self.assertEqual(total(runs, "reads"), total(blocks, "reads") + 3)  # ID 46
        self.assertEqual(total(runs, "reads"), 4279)
        self.assertEqual(total(runs, "write_attempts"), 174)
        self.assertEqual(total(blocks, "writes_accepted"), 173)
        self.assertEqual(total(blocks, "writes_rejected"), 1)
        for row in runs:
            replies = sum(int(n) for key, n in row.items() if key.startswith("status_"))
            self.assertEqual(replies, int(row["reads"]) + int(row["write_attempts"]))

    def test_field_coverage(self):
        rows = table("fields-observed.csv")
        with (ROOT / "fields.csv").open(encoding="utf-8", newline="") as stream:
            definitions = list(csv.DictReader(stream))
        for key in ("id", "offset", "key"):
            self.assertEqual([r[key] for r in rows], [r[key] for r in definitions])
        self.assertEqual(len(rows), 88)
        self.assertEqual(sum(bool(r["initial_trials"] or r["later_trials"]) for r in rows), 45)
        self.assertEqual(len(table("trend-comparison.csv")), 26)
        trials = table("trials.csv")
        self.assertEqual(len(trials), 47)
        self.assertTrue(all(r["block_verified_twice"] == "True" for r in trials))
        self.assertEqual(len({(r["id"], r["offset"]) for r in trials}), 29)

    def test_calculations(self):
        states = table("calculation-states.csv")
        self.assertEqual(total(states, "count"), 1771)
        equal = [r for r in states if int(r["L1_residual"]) == int(r["L2_residual"]) == 0]
        self.assertEqual(total(equal, "count"), 1474)
        for session in table("sessions.csv"):
            subset = [r for r in states if r["series"] == session["series"]]
            self.assertEqual(total(subset, "count"), int(session["id15"]))
        trials = table("three-point.csv")
        self.assertEqual(len(trials), 32)
        for row in trials:
            for channel in ("L1", "L2"):
                self.assertEqual(row["estimated_" + channel], row["observed_" + channel])

    def test_five_point_validation(self):
        rows = [r for r in table("validation.csv") if r["control"] == "False"]
        self.assertEqual(len(rows), 24)
        self.assertEqual({int(r["segment"]) for r in rows}, {1, 2, 3, 4})
        for row in rows:
            x = [-20, int(row["x2"]), int(row["x3"]), int(row["x4"]), 20]
            y = [int(row[f"y{i}"]) for i in range(1, 6)]
            a = int(row["segment"]) - 1
            b = a + 1
            q = Fraction(y[a] * x[b] - y[b] * x[a], x[b] - x[a])
            self.assertEqual(q, Fraction(row["exact"]))
            base = estimate_at_zero((x[a], y[a]), (x[b], y[b]))
            self.assertEqual(base, int(row["measured"]))
            offset = 26 if row["channel"] == "L1" else 2
            self.assertEqual(min(70, base + offset), int(row["target"]))
            self.assertEqual(row["high_correction"], row["high_from_tenths"])
        for key, count in (("whole", 8), ("tenths", 16), ("upper_tenth", 24),
                           ("lower_tenth", 8), ("hundredths", 8)):
            self.assertEqual(sum(r[key] == r["measured"] for r in rows), count)
        self.assertEqual(sum(r["correction_given_base"] == r["high_correction"] for r in rows), 18)

    def test_update_windows(self):
        windows = table("windows.csv")
        self.assertEqual(len(windows), 31)
        self.assertTrue(all(r["stable3"] == "True" for r in windows))
        transitions = table("transitions.csv")
        self.assertEqual(len(transitions), 13)
        for row in transitions:
            counts = ("both_old", "L1_first", "L2_first", "both_new", "other")
            self.assertEqual(sum(int(row[k]) for k in counts), 21)
        self.assertEqual(total(transitions, "L1_first"), 2)
        self.assertEqual(max(int(r["both_old"]) for r in transitions), 9)
