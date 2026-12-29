import struct
import unittest

from tools.outool import ek1
from tools.outool.alarm_menu import alarm_rows
from tools.outool.rpc import opaque, words


class EK1Tests(unittest.TestCase):
    def test_alarm_group_bench_words(self):
        # Unit 1, register 305, 27 and 29 December 2026.
        observed = (0x24, 0x44, 0x64, 0x84, 0xa4, 0xc4, 0xe4, 0x104, 0x124, 0x144)
        for group, word in enumerate(observed, 1):
            with self.subTest(group=group):
                self.assertEqual(ek1.alarm(word), (False, False, 1, group))

    def test_empty_alarm_menus(self):
        refs = words(2, 1, 30) + bytes(20)
        empty = words(2, 1, 10)
        self.assertEqual(alarm_rows(refs, empty, empty, refs), [])
        for data in [refs[:-1], refs + b"x", words(1, 0), words(0, 0)]:
            with self.assertRaises(ValueError):
                alarm_rows(data, empty, empty, refs)

    def test_alarm_menu_keeps_repeated_ids_in_order(self):
        def strings(*rows):
            return words(1) + b"".join(words(1, 10) + opaque(s + b"junk") + words(len(s))
                                       for s in rows) + words(0)

        obj = 38600704
        ref = words(1, 30, 106, obj, 75, 0xffffffff)
        refs = words(1) + ref * 2 + words(0)
        labels = strings("Lämpö".encode(), b"Second")
        details = strings(b"a\xa3\xa3b", b"c\xa3d")
        self.assertEqual(alarm_rows(refs, labels, details, refs),
                         [(0, obj, "Lämpö", ("a", "", "b")), (1, obj, "Second", ("c", "d"))])
        one = words(1) + ref + words(0)
        changed = refs.replace(words(obj), words(obj + 1))
        invalid = words(1, 1, 10) + opaque(b"x") + words(2, 0)
        for first, text, last in [(refs, labels, changed), (one, labels, one),
                                  (refs, strings(b"short"), refs), (refs, invalid, refs),
                                  (refs, labels[:-1], refs), (refs, labels + b"junk", refs),
                                  (refs, strings(b"bad\0text", b"ok"), refs),
                                  (refs.replace(words(75), words(85)), labels, refs)]:
            with self.subTest(length=len(text)), self.assertRaises(ValueError):
                alarm_rows(first, text, details, last)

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
