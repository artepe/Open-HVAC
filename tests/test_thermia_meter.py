import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import thermia_meter as meter

PHASES = [123, 234, 345, 23001, 23102, 23203, 4001, 4012, 4023, 280, 540, 800, 42]


class MeterTests(unittest.TestCase):
    def test_scales_and_word_order(self):
        data = meter.decode(PHASES, [7, 1])
        self.assertEqual(data["l3_a"], 3.45)
        self.assertEqual(data["l2_neutral_v"], 231.02)
        self.assertEqual(data["l3_l1_v"], 402.3)
        self.assertEqual(data["power_w"], 1620)
        self.assertEqual(data["meter_kwh"], 42)
        self.assertEqual(data["total_kwh"], 6554.3)

    def test_incomplete(self):
        for phases, energy in [(PHASES[:-1], [1, 2]), (PHASES, [1])]:
            with self.assertRaises(ValueError):
                meter.decode(phases, energy)

    @patch.object(meter, "read", return_value=[9, 1])
    def test_version_gate(self, read):
        with self.assertRaises(ValueError):
            meter.snapshot(None, 3)
        read.assert_called_once_with(None, 3, 1, 4, 57, 2)

    @patch.object(meter, "read", side_effect=[[14, 0], PHASES, [10, 0]])
    def test_only_meter_blocks(self, read):
        self.assertEqual(meter.snapshot(None, 3)["total_kwh"], 1)
        self.assertEqual(read.call_args_list, [
            call(None, 3, 1, 4, 57, 2),
            call(None, 3, 2, 4, 69, 13),
            call(None, 3, 3, 4, 83, 2),
        ])

    def test_signed_power_and_unsigned_counter(self):
        data = meter.decode(PHASES[:9] + [65535, 100, 65436, 42], [65535, 1])
        self.assertEqual(data["l1_w"], -1)
        self.assertEqual(data["l3_w"], -100)
        self.assertEqual(data["power_w"], -1)
        self.assertEqual(data["total_kwh"], 13107.1)

    def test_ambiguous_values_do_not_create_spikes(self):
        for index, value in [(0, 65535), (4, 32767), (9, 32767)]:
            words = PHASES.copy()
            words[index] = value
            with self.assertRaises(ValueError):
                meter.decode(words, [0, 1])
        with self.assertRaises(ValueError):
            meter.decode(PHASES, [65535, 65535])

    def test_wire_snapshot(self):
        sock = Mock()
        replies = []
        requests = []
        for tx, address, values in [(1, 57, [14, 0]), (2, 69, PHASES), (3, 83, [7, 1])]:
            count = len(values)
            requests.append(call(struct.pack(">HHHBBHH", tx, 0, 6, 3, 4, address, count)))
            replies.append(struct.pack(">HHHB", tx, 0, 3 + count * 2, 3))
            replies.append(struct.pack(f">BB{count}H", 4, count * 2, *values))
        sock.recv.side_effect = replies
        self.assertEqual(meter.snapshot(sock, 3)["total_kwh"], 6554.3)
        self.assertEqual(sock.sendall.call_args_list, requests)
