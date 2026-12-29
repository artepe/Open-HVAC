"""The block catalogue and our own simulation models. No vendor files."""

import json
import math
import sys
import unittest
from datetime import datetime
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_blocks as blocks
finally:
    sys.path.pop(0)

# Short series that were recorded from the original libraries: waiting time, changed inputs, changed outputs.
EXAMPLES = json.loads(Path(__file__).with_name("ouflex_block_examples.json").read_text())


class Bench:
    """One model with its own clock."""

    def __init__(self, name, start=datetime(2026, 1, 15, 12, 0), unconnected=(), **inputs):
        self.clock = blocks.Clock(start)
        self.model = blocks.Model(name, self.clock)
        for pin in unconnected:
            self.model.set(pin, self.model.get(pin), blocks.UNCONNECTED)
        self.after(0, **inputs)

    def after(self, seconds, **inputs):
        self.clock.elapsed += round(seconds * 1000)
        for name, value in inputs.items():
            self.model.set(name, value)
        self.model.step()
        return self.model


class CatalogueTest(unittest.TestCase):
    def test_complete(self):
        self.assertEqual(len(blocks.CATALOG), 46)
        self.assertEqual(set(blocks.MODELS), set(blocks.CATALOG))
        self.assertEqual(set(EXAMPLES), set(blocks.CATALOG) - blocks.APPROXIMATE)
        for name, entry in blocks.CATALOG.items():
            with self.subTest(name):
                self.assertTrue(entry["group"] and entry["text"].endswith("."))
                self.assertRegex(entry["sha256"], "^[0-9a-f]{64}$")
                self.assertLessEqual(set(entry["notes"]), set(blocks.PORTS[name]))
                self.assertTrue(any(p.direction == "output" for p in blocks.PORTS[name].values()))

    def test_pins(self):
        pin = blocks.PORTS["Curve_5p"]["In2"]
        self.assertEqual((pin.direction, pin.type, pin.default, pin.optional, pin.written), ("input", "real", -10, False, True))
        self.assertTrue(blocks.PORTS["Add"]["B8"].optional)
        self.assertEqual({p.name for p in blocks.PORTS["AnalogAlarm"].values() if p.written},
                         {name for name in blocks.ALARM_PINS if name.endswith("Wr")})
        self.assertEqual(sum(p.direction == "internal" for p in blocks.PORTS["DataStorageAn"].values()), 61)

    def test_library_version(self):
        with self.assertRaisesRegex(ValueError, "another version"):
            blocks.library({blocks.library_path("Add"): b"other"}, "Add")
        with self.assertRaisesRegex(ValueError, "missing"):
            blocks.library({}, "Add")


class ModelTest(unittest.TestCase):
    def test_recorded_examples(self):
        for name, example in EXAMPLES.items():
            with self.subTest(name):
                model, expected = blocks.Model(name, clock := blocks.Clock(datetime(2026, 1, 15, 12, 0))), {}
                for pin in example["unconnected"]:
                    model.set(pin, model.get(pin), blocks.UNCONNECTED)
                for wait, given, changed in example["steps"]:
                    clock.elapsed += wait
                    for pin, value in given.items():
                        model.set(pin, value, model.status[pin])
                    model.step()
                    expected.update(changed)
                    for pin, value in expected.items():
                        result = model.get(pin)
                        if value is None:
                            self.assertTrue(math.isnan(result))
                        else:
                            self.assertAlmostEqual(result, value, places=6 if abs(value) < 100 else 3, msg=pin)

    def test_heating_curve(self):
        for outdoor, supply in ((-30, 37), (-20, 34), (-10, 31), (0, 28), (5, 26.5), (20, 22), (30, 19)):
            model = Bench("Curve_5p", Input=outdoor).model
            self.assertAlmostEqual(model.Output, supply, places=4)
        model = Bench("Curve_5p", Input=-15, Out1=80, Max=45).model
        self.assertEqual((model.Output, model.CurveOut, model.MaxLimitEffect), (45, 55.5, -10.5))
        self.assertEqual(Bench("Curve_5p", In2=-25).model.In2, -20)

    def test_controller(self):
        bench = Bench("Pid", SetPoint=50, Measure=40, P=100, I=50, Balance=20, CtrlSpace=1, DeadBand=0.5)
        # 10 degrees too cold in a band of 100 is 10 %. The first run also integrates over the 60 s since the start.
        self.assertEqual(bench.model.Output, 20 + 10 + 12)
        self.assertAlmostEqual(bench.after(1).Output, 42.2, places=4)  # the integral part adds 10 % in 50 s
        self.assertAlmostEqual(bench.after(0.5).Output, 42.2, places=4)  # too early for the next run
        for _ in range(2000):
            bench.after(1)
        self.assertEqual(bench.model.Output, 100)
        self.assertLess(bench.after(1, Measure=60).Output, 81)  # comes down at once: no windup
        self.assertEqual(bench.after(1, Enable=0).Output, 0)
        self.assertEqual(bench.after(500, Enable=1, Measure=40).Output, 100)  # the pause counts as integration time

    def test_delays(self):
        bench = Bench("OnOffDelay", Input=0, OnDelay=10, OffDelay=5)
        self.assertEqual([bench.after(t, Input=i).Output for t, i in ((1, 1), (9, 1), (1, 1), (1, 0), (4, 0), (1, 0))],
                         [0, 0, 1, 1, 1, 0])
        bench = Bench("StartDelay", unconnected=["Reset"], DelayTime=3)
        self.assertEqual([bench.after(1).Output for _ in range(4)], [0, 0, 1, 1])
        bench = Bench("Pwm", Input=25, Interval=10)
        states = [bench.after(0.1).Output for _ in range(3000)]
        self.assertAlmostEqual(sum(states[1000:]) / 2000, 0.25, delta=0.02)

    def test_filter(self):
        bench = Bench("SignalFilter", Input=0, TimeConstant=60)
        for _ in range(60):
            bench.after(1, Input=10)
        self.assertAlmostEqual(bench.model.Output, 10 * (1 - math.exp(-1)), places=3)

    def test_motor(self):
        bench = Bench("MotorDriverV", unconnected=["CalibEn", "ForceCalib", "ManualOn", "BreakBand", "DeadBand"],
                      Input=50, OpenTime=60, CloseTime=30)
        for _ in range(300):
            bench.after(0.1)
        self.assertAlmostEqual(bench.model.Output, 50, delta=0.6)
        for _ in range(60):
            bench.after(0.1, Input=0)
        self.assertAlmostEqual(bench.model.Output, 30, delta=0.6)

    def test_alarm_and_its_object(self):
        bench = Bench("AnalogAlarm", unconnected=["HighLimit"], Input=20, LowLimit=8, Hysteresis=2, EntryDelay=300)
        self.assertEqual((bench.model.AlarmCondition, bench.model.ActDelayWr, bench.model.IsInactive), (0, 300, 1))
        self.assertEqual([bench.after(1, Input=v).AlarmCondition for v in (7.9, 9, 10.1)], [1, 1, 0])
        model = bench.after(1, Input=5, EvState=1, AckTrans=0x60)  # the alarm object reports an active alarm
        self.assertEqual((model.IsActive, model.IsAcked), (1, 0))
        self.assertEqual(bench.after(1, AckTrans=0xE0).IsAcked, 1)
        self.assertEqual(bench.after(1, EvState=0, Input=20).IsInactive, 1)

    def test_clock(self):
        bench = Bench("DateTime", datetime(2026, 12, 27, 23, 59, 58))
        self.assertEqual((bench.model.DayOfWeek, bench.model.Hour), (7, 23))
        model = bench.after(3)
        self.assertEqual((model.Day, model.DayOfWeek, model.Hour, model.Sec), (28, 1, 0, 1))


if __name__ == "__main__":
    unittest.main()
