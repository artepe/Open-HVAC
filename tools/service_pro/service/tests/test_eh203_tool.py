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

    def test_write_access_default_and_explicit_opt_out(self):
        for body, expected in (({}, True), ({"writes": True}, True), ({"writes": False}, False),
                               ({"writes": "false"}, False)):
            with patch.object(self.tool, "start_child") as start, patch.object(self.tool, "call"):
                self.tool.handle("start", {"port": "/dev/cu.usbserial-TEST", **body})
                start.assert_called_once_with("/dev/cu.usbserial-TEST", expected)

    def test_calls_need_a_running_panel(self):
        for action in ("write", "undo", "refresh", "pause"):
            with self.assertRaisesRegex(ValueError, "not running"):
                self.tool.handle(action, {"key": "dhw_setpoint", "value": "55", "expected": "02 26", "n": 1})

    def test_unknown_action(self):
        with self.assertRaisesRegex(ValueError, "Unknown"):
            self.tool.handle("format", {})


if __name__ == "__main__":
    unittest.main()
