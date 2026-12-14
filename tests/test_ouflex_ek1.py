import struct
import unittest

from tools.outool import ek1


class EK1Tests(unittest.TestCase):
    def test_alarm_masks(self):
        self.assertEqual(ek1.alarm(0x28), (False, False, 2, 1))
        self.assertEqual(ek1.alarm(0x2d), (True, False, 3, 1))
        self.assertEqual(ek1.alarm(0x44), (False, False, 1, 2))
        self.assertTrue(ek1.alarm(0x2b).unacknowledged)
        for word in (-1, 65536, True):
            with self.assertRaises(ValueError):
                ek1.alarm(word)

    def test_delays(self):
        data = struct.pack(">4I", 65, 65, 600, 5) + bytes(28)
        self.assertEqual(ek1.alarm_delays(38600718, data), (600, 5))
        for obj, body in [(38600713, data), (38600718, data[:-1]), (38600718, bytes(44))]:
            with self.assertRaises(ValueError):
                ek1.alarm_delays(obj, body)

    def test_calendar(self):
        for prop in (543, 588, 604):
            base = [0, 0, 255, 0] if prop == 543 else [0, 0, 0, 65535]
            data = base * 30
            if prop == 588:
                data[:4] = [127, 0, 0, 0]
            self.assertEqual(ek1.calendar_changes(prop, data), [])
            data[4] = data[116] = 8
            self.assertEqual(ek1.calendar_changes(prop, data), [1, 29])
        for data in ([0]*119, [-1]*120):
            with self.assertRaises(ValueError):
                ek1.calendar_changes(604, data)

    def test_empty_exception(self):
        reply = struct.pack(">3I", 2, 1, 20) + bytes(84)
        check = ek1.empty_exception_calendar
        self.assertTrue(check(72155136, 543, reply))
        self.assertFalse(check(72155136, 543, reply, 0))
        self.assertFalse(check(72155136, 543, reply[:-1] + b'x'))
        self.assertFalse(check(72155148, 543, reply))
        self.assertFalse(check(72155136, 588, reply))

    def test_message_slots(self):
        record = bytearray(272)
        struct.pack_into("<I", record, 8, 38600711)
        record[25:34] = 'Lämpö'.encode() + b'\0x'
        data = bytes(record) + bytes(272) + bytes(record)
        self.assertEqual(ek1.messages(data), [(0, 38600711, 'Lämpö'), (2, 38600711, 'Lämpö')])
        for broken in (data[:-1], b'x'*272, bytes(record[:25]) + b'x'*247):
            with self.assertRaises(ValueError):
                ek1.messages(broken)
