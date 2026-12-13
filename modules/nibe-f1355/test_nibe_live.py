import unittest
from functools import reduce
from operator import xor

from nibe_live import NibeF1355, decode_table, frames


def frame(command, payload):
    payload = payload.replace(b"\x5c", b"\x5c\x5c")
    body = bytes((0, 0x20, command, len(payload))) + payload
    checksum = reduce(xor, body)
    return b"\x5c" + body + bytes([0xC5 if checksum == 0x5C else checksum])


def row(address, word):
    return address.to_bytes(2, "little") + word.to_bytes(2, "little")


class NibeTests(unittest.TestCase):
    def test_temperatures_and_unused_slots(self):
        data = row(40004, 56) + row(40008, 272) + row(40012, 254) + row(0xFFFF, 0)
        points = {p["register"]: p["value"] for p in NibeF1355(True).decode(frame(0x68, data))}
        self.assertEqual(points, {40004: 5.6, 40008: 27.2, 40012: 25.4})

    def test_model_detection_before_readings(self):
        driver = NibeF1355()
        table = frame(0x68, row(40004, 0xFFCE))
        self.assertEqual(driver.decode(table), [])
        driver.decode(frame(0x6D, b"\x01\x12\x34F1355-28"))
        self.assertEqual(driver.identity, "gateway_product_info")
        self.assertEqual(driver.firmware, 0x1234)
        self.assertEqual(driver.decode(table)[0]["value"], -5)

    def test_wrong_model_even_when_configured(self):
        with self.assertRaises(RuntimeError):
            NibeF1355(True).decode(frame(0x6D, b"\x01\x12\x34F1255-12"))

    def test_escaped_word_and_bad_checksum(self):
        packet = frame(0x68, row(40004, 0x005C))
        self.assertEqual(NibeF1355(True).decode(packet)[0]["value"], 9.2)
        with self.assertRaises(ValueError):
            frames(packet[:-1] + bytes([packet[-1] ^ 1]))
        with self.assertRaises(ValueError):
            frames(packet[:-1])

    def test_unsigned_sentinel_and_different_counter_words(self):
        data = row(43436, 0xFF) + row(43414, 0x0023) + row(43415, 0x0001)
        points = {p["register"]: p["value"] for p in decode_table(data)}
        self.assertIsNone(points[43436])
        self.assertEqual(points[43414], 65571)
        self.assertEqual(list(decode_table(row(43414, 0x0023))), [])

    def test_state_and_binary(self):
        data = row(43426, 60) + row(43435, 1)
        points = list(decode_table(data))
        self.assertEqual(points[0]["state_label"], "running")
        self.assertIs(points[1]["value"], True)

    def test_conflicting_words(self):
        with self.assertRaises(ValueError):
            list(decode_table(row(40004, 1) + row(40004, 2)))


if __name__ == "__main__":
    unittest.main()
