"""Synthetic replies only. No site identifiers or device access."""

import unittest

from tools.eh203_calculation_216 import decode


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
        frame = calculation(p0=47, p14=43, p16=70)
        self.assertEqual(decode(identity(), frame)["L1"]["quality"], "mode_unknown")
        result = decode(identity(), frame, reply(42, [0, 0]))
        self.assertEqual(result["L1"]["difference_c"], -4)
        self.assertEqual(result["L1"]["quality"], "unexplained_or_updating")
        self.assertEqual(result["unmapped_nonzero"], {16: 70})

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
