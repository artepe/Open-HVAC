"""Offline checks for the S203 USB console tool. No serial port or vendor files needed."""
import json
import unittest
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
        self.assertEqual(port.values[(459, 85)], 4.0)

    def test_guarded_write_out_of_range(self):
        port = FakePort({(459, 85): 4.0}, limits={(459, 85): (0.5, 5.0)})
        r = console(port, write=True).guarded_write(459, 85, "9.0", "4.0", hold=0, out=lambda r: None)
        self.assertEqual(r["set"], "ERROR")
        self.assertTrue(r["restored"])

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
