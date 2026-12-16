"""Offline checks for the S203 USB console tool. No serial port or vendor files needed."""
import json
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

from tools.service_pro.s203 import s203_usb as u

MAP = Path(__file__).resolve().parents[1] / "tools/service_pro/s203/s203.json"


class FakePort:
    """Controller stand-in: GETVALUESTRUCT/SETVALUE on a dict, limits like the real unit."""

    def __init__(self, values, limits=None):
        self.values, self.limits, self.sent, self.out = dict(values), limits or {}, [], b""

    def reset_input_buffer(self):
        self.out = b""

    def write(self, data):
        self.sent.append(data)
        parts = data.decode("ascii").rstrip("\r").split(" ")
        key = (int(parts[1]), int(parts[2])) if len(parts) > 2 else None
        if parts[0] == "GETVALUE":
            ans = {(1, 28): "S203 16M", (1, 12): "3.0.10"}[key]
        elif parts[0] == "GETVALUESTRUCT":
            v = self.values.get(key)
            ans = "%d %d:8#0#%.3f#" % (key + (v,)) if v is not None else "ERROR"
        elif parts[0] == "SETVALUE":
            lo, hi = self.limits.get(key, (-1e9, 1e9))
            v = float(parts[3])
            ans = "OK" if key in self.values and lo <= v <= hi else "ERROR"
            if ans == "OK":
                self.values[key] = v
        self.out = (ans + "\r\n").encode()

    def read(self, n):
        o, self.out = self.out, b""
        return o


def console(port, write=False):
    return u.Console(port, write=write, gap=0)


class S203Usb(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(u.parse("459 85:8#0#4.000#")["value"], "4.000")
        self.assertEqual(u.parse("501 85:29#0#1#")["value"], "1")
        self.assertEqual(u.parse("1 28:10#0#{8#8#S203 16M}")["value"], "{8#8#S203 16M}")
        self.assertIsNone(u.parse("ERROR"))

    def test_allow_list(self):
        self.assertTrue(u.allowed("GETVALUESTRUCT 21 85"))
        self.assertFalse(u.allowed("SETVALUE 459 85 3.5"))
        self.assertTrue(u.allowed("SETVALUE 459 85 3.5", write=True))
        self.assertTrue(u.allowed("SETVALUESTRUCT 459 85 8#0#3.000#", write=True))
        for bad in ("FORMAT A:", "DIR A:", "UPLOAD config.cfg", "BOOT", "ERASEPARAMS", "SETKEY x",
                    "UPDATE_FIRMWARE 1", "SETVALUE 459 85 3.5\rBOOT", "SETVALUE 459 85 1e3",
                    "SETVALUE 459 85 3.5\n", "GETVALUESTRUCT 21 85\n"):
            self.assertFalse(u.allowed(bad, write=True), bad)

    def test_read_console_refuses_set(self):
        with self.assertRaises(PermissionError):
            console(FakePort({(459, 85): 4.0})).cmd("SETVALUE 459 85 3.5")

    def test_guarded_write_restores(self):
        port = FakePort({(459, 85): 4.0})
        r = console(port, write=True).guarded_write(459, 85, "3.5", "4.0", hold=0, out=lambda r: None)
        self.assertEqual((r["set"], r["restore"], r["restored"]), ("OK", "OK", True))
        self.assertTrue(r["ok"])
        self.assertEqual(r["readback"], ["3.500"])
        self.assertEqual(port.values[(459, 85)], 4.0)

    def test_wrong_device_or_mismatched_response(self):
        con = console(None, write=True)
        con.cmd = Mock(side_effect=["S203 other", "3.0.10", "458 85:8#0#4.000#", "459 85:8#1#4.000#"])
        with self.assertRaises(SystemExit):
            con.identify()
        self.assertIsNone(con.get(459, 85))
        self.assertIsNone(con.get(459, 85))

    def test_guarded_write_out_of_range(self):
        port = FakePort({(459, 85): 4.0}, limits={(459, 85): (0.5, 5.0)})
        for obj, value in [(459, "9.0"), (21, "1"), (99999, "0")]:
            with self.assertRaises(ValueError):
                console(port, write=True).guarded_write(obj, 85, value, "4.0", hold=0)
        self.assertFalse(port.sent)

    def test_rejected_write_has_nonzero_cli_status_even_if_original_is_intact(self):
        port = FakePort({(459, 85): 4.0}, limits={(459, 85): (4, 5)})
        port.close = Mock()
        with patch.object(u.Console, "open", return_value=console(port, write=True)):
            with self.assertRaises(SystemExit) as exc:
                u.main(["write", "459", "85", "3.5", "--expect", "4", "--hold", "0"])
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual([cmd for cmd in port.sent if cmd.startswith(b"SET")], [b"SETVALUE 459 85 3.5\r"])

    def test_false_ack_change_during_hold_and_failed_restore(self):
        for reading, current, restore, after in [
                ("4.0", "4.0", None, "4.0"), ("3.5", "4.5", None, "4.5"),
                ("3.5", "3.5", "ERROR", "4.0"), ("3.5", "3.5", "OK", "3.5"),
                (None, "3.5", "OK", "4.0")]:
            con = console(None, write=True)
            con.get = Mock(side_effect=[{"value": v} if v else None for v in ("4.0", reading, current, after)])
            con.cmd = Mock(side_effect=["OK", restore])
            result = con.guarded_write(459, 85, "3.5", "4", hold=0, out=lambda r: None)
            self.assertFalse(result["ok"])
            self.assertEqual(con.cmd.call_count, 2 if restore else 1)

    def test_lost_ack_restores_only_if_target_was_applied(self):
        con = console(None, write=True)
        con.get = Mock(side_effect=[{"value": v} for v in ("4", "3.5", "4.000")])
        con.cmd = Mock(side_effect=["", "OK"])
        result = con.guarded_write(459, 85, "3.5", "4", hold=0, out=lambda r: None)
        self.assertTrue(result["restored"])
        self.assertFalse(result["ok"])

    def test_guarded_write_aborts_on_unexpected_original(self):
        port = FakePort({(459, 85): 4.5})
        with self.assertRaises(SystemExit):
            console(port, write=True).guarded_write(459, 85, "3.5", "4.0", hold=0, out=lambda r: None)
        self.assertEqual(len([s for s in port.sent if s.startswith(b"SET")]), 0)

    def test_map(self):
        m = json.loads(MAP.read_text(encoding="utf-8"))
        self.assertEqual((m["model"], m["version"]), ("S203 16M", "3.0.10"))
        self.assertEqual(len(m["points"]), 640)
        self.assertEqual(sum(1 for p in m["points"] if p["modbus"]), 618)
        out = next(p for p in m["points"] if (p["object"], p["property"]) == (21, 85))
        self.assertEqual(out["modbus"], {"address": 201, "pdu": 200, "format": "S16", "scaling": "10"})


if __name__ == "__main__":
    unittest.main()
