"""Synthetic replies only. No site identifiers or device access."""

import csv
from pathlib import Path
import unittest

from tools.eh203_calculation_216 import decode, estimate_at_zero, estimate_curve


def reply(index, data, status=6):
    body = bytes([status, len(data) + 2, 0, index]) + bytes(data)
    return bytes([2]) + body + bytes([sum(body) % 256])


def identity(version=216):
    data = bytearray(31)
    data[4:18] = b"203\x00" + bytes([version]) + b"Sep 16 10"
    return reply(1, data)


def calculation(**fields):
    data = bytearray(31)
    for offset, value in fields.items():
        data[int(offset[1:])] = value % 256
    return reply(15, data)


class TestCalculation216(unittest.TestCase):
    def test_supply_targets(self):
        frame = calculation(p0=47, p6=3, p9=-3, p11=20, p13=3, p14=70,
                            p15=42, p21=2, p26=44)
        result = decode(identity(), frame, reply(42, [0, 0]))
        self.assertEqual(result["L1"]["terms_c"]["high_limit"], -3)
        self.assertEqual(result["L1"]["target_c"], 70)
        self.assertEqual(result["L2"]["terms_c"]["curve"], 42)
        self.assertEqual(result["L2"]["target_c"], 44)
        for channel in ("L1", "L2"):
            self.assertEqual(result[channel]["quality"], "terms_add_up")

    def test_night_and_standby(self):
        frame = calculation(p0=47, p4=-10, p6=3, p10=4, p11=20, p13=3,
                            p14=67, p15=42, p21=2, p26=10)
        result = decode(identity(), frame, reply(42, [0, 0x32]))
        self.assertEqual(result["L1"]["mode_code"], 2)
        self.assertEqual(result["L1"]["difference_c"], 0)
        self.assertEqual(result["L2"]["quality"], "standby")

    def test_unknowns_and_incomplete_update(self):
        frame = calculation(p0=47, p14=43, p17=70)
        self.assertEqual(decode(identity(), frame)["L1"]["quality"], "mode_unknown")
        result = decode(identity(), frame, reply(42, [0, 0]))
        self.assertEqual(result["L1"]["difference_c"], -4)
        self.assertEqual(result["L1"]["quality"], "unexplained_or_updating")
        self.assertEqual(result["unmapped_nonzero"], {17: 70})

    def test_room_compensation_and_outdoor_delay(self):
        frame = calculation(p0=60, p7=-15, p14=45, p15=63, p16=8, p22=-21, p23=0, p26=50)
        result = decode(identity(), frame, reply(42, [0, 0]))
        self.assertEqual(result["L1"]["terms_c"]["outdoor_delay"], -15)
        self.assertEqual(result["L2"]["terms_c"]["room"], 8)
        self.assertEqual(result["L2"]["terms_c"]["outdoor_delay"], -21)
        self.assertEqual([result[c]["quality"] for c in ("L1", "L2")], ["terms_add_up"] * 2)
        self.assertEqual(result["unmapped_nonzero"], {})

    def test_relay_bits(self):
        for value, expected in ((7, False), (23, True)):
            result = decode(identity(), calculation(), digital=reply(45, [254, value]))
            self.assertEqual(result["digital_bits"]["relay2"], expected)
            self.assertFalse(result["digital_bits"]["relay1"])

    def test_reject_other_builds_and_malformed_replies(self):
        with self.assertRaises(ValueError):
            decode(identity(218), calculation())
        raw = calculation(p0=31)
        for frame in (raw[:-1], raw[:-1] + bytes([raw[-1] ^ 1]),
                      reply(12, bytes(31)), reply(15, bytes(31), 0x81),
                      reply(15, bytes(31), 5), reply(15, bytes(30))):
            with self.assertRaises(ValueError):
                decode(identity(), frame)
        with self.assertRaises(ValueError):
            decode(identity(), raw, modes=reply(45, bytes(2)))
        with self.assertRaises(ValueError):
            decode(identity(), raw, digital=reply(45, bytes(1)))

    def test_stable_rounding_residual(self):
        frame = calculation(p0=50, p6=3, p9=-5, p11=20, p13=3, p14=70)
        channel = decode(identity(), frame, reply(42, [0, 0]))["L1"]
        self.assertEqual(channel["target_c"], 70)
        self.assertEqual(channel["difference_c"], -1)
        self.assertEqual(channel["terms_c"]["high_limit"], -5)

    def test_device_observations(self):
        fixture = Path(__file__).parent / "fixtures" / "ouman_eh203" / "curves_216.csv"
        with fixture.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 38)
        self.assertEqual(sum(r["series"] == "initial" for r in rows), 14)
        for channel in ("L1", "L2"):
            count = sum(r["series"] == "validation" and r["channel"] == channel for r in rows)
            self.assertEqual(count, 12)
        for row in rows:
            with self.subTest(case=row["case"], channel=row["channel"]):
                left = int(row["x0"]), int(row["y0"])
                right = int(row["x1"]), int(row["y1"])
                self.assertEqual(estimate_at_zero(left, right), int(row["curve_c"]))
                self.assertEqual(estimate_curve([left, right], 0), int(row["curve_c"]))

    def test_measured_outdoor_temperatures(self):
        fixture = Path(__file__).parent / "fixtures" / "ouman_eh203" / "outdoor_216.csv"
        with fixture.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual((float(rows[0]["outdoor_c"]), float(rows[-1]["outdoor_c"])), (-40, 35))
        curves = {"l1": [(-20, 75), (0, 45), (20, 25)], "l2": [(-20, 84), (0, 42), (20, 20)]}
        for row in rows:
            for channel, points in curves.items():
                with self.subTest(outdoor=row["outdoor_c"], channel=channel):
                    curve = int(row[channel + "_curve"])
                    self.assertEqual(estimate_curve(points, float(row["outdoor_c"])), curve)
                    self.assertEqual(int(row[channel + "_target"]), max(15, min(70, curve)))

    def test_curve_estimate(self):
        five = [(-20, 60), (-10, 52), (0, 47), (10, 33), (20, 20)]
        self.assertEqual([estimate_curve(five, t) for t in (-30, -20, -15, -10, 5, 20, 30)],
                         [68, 60, 56, 52, 40, 20, 7])
        self.assertEqual([estimate_curve(five, t) for t in (-4.6, -4.5, -4.4, 4.4, 4.5, 4.6)], [50, 50, 49, 41, 40, 40])
        for points in ([(0, 42)], [(0, 42), (0, 20)], [(-20, 20), (20, 42)], [(20, 20), (-20, 42)]):
            with self.assertRaises(ValueError):
                estimate_curve(points, 0)

    def test_rounding_boundary(self):
        self.assertEqual(estimate_at_zero((-6, 47), (9, 33)), 41)    # 41.4000
        self.assertEqual(estimate_at_zero((-6, 47), (11, 34)), 43)   # 42.4118
        self.assertEqual(estimate_at_zero((-2, 42), (10, 33)), 41)   # 40.5000
        self.assertEqual(estimate_at_zero((0, 47), (10, 33)), 47)

    def test_reject_unsupported_segments(self):
        for left, right in [((0, 42), (0, 20)), ((2, 42), (10, 20)),
                            ((-2, 20), (10, 42)), ((-2.5, 42), (10, 20)),
                            ((-21, 50), (10, 20)), ((-10, 42), (10, 2))]:
            with self.assertRaises(ValueError):
                estimate_at_zero(left, right)
