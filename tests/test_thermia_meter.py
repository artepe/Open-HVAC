import sys
import unittest
from pathlib import Path
from unittest.mock import call, patch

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
