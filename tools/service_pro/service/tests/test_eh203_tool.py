import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eh203_tool import EH203  # noqa: E402


class EH203ToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tool = EH203(Path(self.tmp.name), root=Path(self.tmp.name) / "missing")

    def tearDown(self):
        self.tool.stop_child()
        self.tmp.cleanup()

    def test_state_when_not_running(self):
        self.assertEqual(self.tool.handle("state", {}), {"running": False})

    def test_port_name_is_checked_before_anything_starts(self):
        for bad in ("", "/etc/passwd", "/dev/cu.x; rm", "--allow-writes"):
            with self.assertRaisesRegex(ValueError, "serial port"):
                self.tool.handle("start", {"port": bad})
        self.assertFalse(self.tool.running())

    def test_missing_panel_is_reported(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            self.tool.handle("start", {"port": "/dev/cu.usbserial-TEST"})

    def test_write_access_requires_explicit_opt_in(self):
        for body, expected in (({}, False), ({"writes": True}, True), ({"writes": False}, False),
                               ({"writes": "false"}, False)):
            with patch.object(self.tool, "start_child") as start, patch.object(self.tool, "call"):
                self.tool.handle("start", {"port": "/dev/cu.usbserial-TEST", **body})
                start.assert_called_once_with("/dev/cu.usbserial-TEST", expected)

    def test_calls_need_a_running_panel(self):
        for action in ("write", "undo", "refresh", "pause"):
            with self.assertRaisesRegex(ValueError, "not running"):
                self.tool.handle(action, {"key": "dhw_setpoint", "value": "55", "expected": "02 26", "n": 1})

    def test_demo_round_trip_is_isolated_from_live_port_and_journal(self):
        self.tool.root = Path(__file__).resolve().parents[4]
        state = self.tool.handle("open", {})
        self.assertTrue(state["demo"])
        self.assertIsNone(state["serial"])
        self.assertIn("--demo", self.tool.proc.args)
        self.assertNotIn("--port", self.tool.proc.args)
        self.assertNotIn("--journal", self.tool.proc.args)
        self.assertEqual(self.tool.handle("open", {})["session"], state["session"])
        key = "l1_room_setpoint"

        def room(view):
            return next(f for f in view["view"]["fields"] if f["key"] == key)

        old = room(state)
        value = str(float(old["value"]) + state["writes"]["fields"][key]["step"])
        change = dict(session=state["session"], generation=state["generation"], revision=state["revision"],
                      key=key, expected=old["raw"], value=value)
        with self.assertRaisesRegex(ValueError, "Read the controller"):
            self.tool.handle("write", change)
        entry = self.tool.handle("write", dict(change, confirm=True))
        self.assertTrue(entry["simulated"])
        self.assertEqual(entry["result"], "verified")
        self.assertEqual(room(self.tool.handle("state", {}))["value"], value)
        with self.assertRaisesRegex(ValueError, "Read the controller"):
            self.tool.handle("write", dict(change, confirm=True))
        restored = self.tool.handle("undo", dict(change, n=entry["n"], revision=state["revision"]+1, confirm=True))
        self.assertEqual(restored["result"], "verified")
        self.assertEqual(room(self.tool.handle("state", {})), old)
        reset = self.tool.handle("reset", {"session": state["session"]})
        self.assertNotEqual(state["session"], reset["session"])
        self.assertEqual(reset["writes"]["journal"], [])
        self.assertEqual(list(self.tool.data.iterdir()), [])
        for action in ("stop", "start", "write", "undo", "pause", "refresh", "reset"):
            with self.assertRaisesRegex(ValueError, "session changed"):
                self.tool.handle(action, dict(change, confirm=True))

    def test_live_session_cannot_be_reset_or_replaced(self):
        with patch.object(self.tool, "running", return_value=True), patch.object(self.tool, "stop_child") as stop:
            self.tool.serial = "/dev/cu.usbserial-TEST"
            self.tool.session = "live"
            for action in ("start", "reset"):
                with self.assertRaises(ValueError):
                    self.tool.handle(action, dict(session="live", port=self.tool.serial))
            stop.assert_not_called()

    def test_missing_water_measurement_blocks_edits_and_undo(self):
        state = dict(demo=False, view={"points": {"dhw_supply": {"value": 55}}}, revision=1, generation=2,
                     writes=dict(enabled=True, journal=[dict(n=1, generation=2, key="dhw_setpoint")]))
        with patch.object(self.tool, "running", return_value=True), patch.object(self.tool, "call", return_value=state) as call:
            self.tool.serial = "/dev/cu.usbserial-TEST"
            self.tool.session = "live"
            for action in ("write", "undo"):
                with self.assertRaisesRegex(ValueError, "Hot water locked"):
                    self.tool.handle(action, dict(session="live", key="dhw_setpoint", generation=2,
                                                  n=1, revision=1, confirm=True))
            self.assertTrue(all(c.args == ("state",) for c in call.call_args_list))

    def test_unknown_action(self):
        with self.assertRaisesRegex(ValueError, "Unknown"):
            self.tool.handle("format", {})


if __name__ == "__main__":
    unittest.main()
