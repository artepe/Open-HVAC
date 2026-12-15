"""Offline checks for the C203 COM5 USB reader. No serial port or vendor files needed."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.service_pro.c203 import c203_usb as u

FIRMWARE = (b"Build info:VER_4.3.4_END-1680 Not modified\n\rBuild date:12:37:31 Feb  8 2019\n\r"
            b"SVN url:example\r\nOK\r\n")
VALUES = {(1, 28): "10#0#{4#4#C203}", (1, 70): "10#0#{8#8#Ouflex C}", (1, 12): "10#0#{5#5#1.5.4}",
          (1, 31): "10#0#{7#7#OuflexC}", (1, 630): "10#0#{5#5#4.3.4}", (1, 629): "10#0#{9#9#4.3.4 4MB}",
          (20, 85): "8#0#-8.691#", (24, 85): "8#0#50.021#", (246, 85): "29#0#1#",
          (2838, 662): "29#0#0#", (39, 85): "8#0#23.260#"}


class FakePort:
    """Byte-level stand-in for the controller's service console."""

    def __init__(self, values=VALUES):
        self.values, self.sent, self.out = dict(values), [], bytearray()

    def reset_input_buffer(self):
        self.out.clear()

    def write(self, data):
        self.sent.append(data)
        cmd = data.decode("ascii").rstrip("\r")
        u.check(cmd)  # the device side must never see anything else
        if cmd == "FIRMWARE":
            self.out += FIRMWARE
        elif cmd == "READHWVER":
            self.out += b"2.0\r\n"
        else:
            _, obj, prop = cmd.split()
            v = self.values.get((int(obj), int(prop)))
            self.out += (f"{obj} {prop}:{v}\r\n" if v else "ERROR\r\n").encode()

    def flush(self):
        pass

    def read(self, n):
        chunk = bytes(self.out[:n])
        del self.out[:n]
        return chunk

    def close(self):
        pass


def session(values=VALUES, record=None):
    s = u.Session("test", record, gap=0)
    s.usb = FakePort(values)
    return s


POINTS = [
    dict(address=201, name="Outdoor temperature", objectid=20, propertyid=85, pointtype=6, enum="", decimals=1),
    dict(address=209, name="L2 menovesi", objectid=24, propertyid=85, pointtype=6, enum="", decimals=1),
    dict(address=278, name="H2 control circuit", objectid=246, propertyid=85, pointtype=13,
         enum="0=Not in use;1=In use", decimals=0),
    dict(address=517, name="UI1 anturivika", objectid=2838, propertyid=662, pointtype=14, enum="", decimals=0),
    dict(address=999, name="Puuttuva", objectid=999, propertyid=85, pointtype=13, enum="", decimals=0),
    dict(address=2, name="Vuosi", objectid=None, propertyid=None, pointtype=0, enum="", decimals=0),
]


class AllowList(unittest.TestCase):
    def test_reads_pass(self):
        for cmd in ("GETVALUESTRUCT 20 85", "GETVALUESTRUCT 2838 662", "FIRMWARE", "READHWVER"):
            self.assertEqual(u.check(cmd), cmd)

    def test_everything_else_is_refused(self):
        for cmd in ("SETVALUE 254 85 1", "SETVALUESTRUCT 254 85 \"8#0#1.0#\"", "SETVALUESTRUCT_BY_NAME x 85 1",
                    "DOWNLOAD a 0", "UPLOAD a", "FORMAT A", "BOOT", "DEL a", "REMOVEFILE a", "ERASEPARAMS",
                    "UPDATE_FIRMWARE 1", "GETKEY", "SETKEY 1", "READSERIALNUMBER", "DEBUG 1", "SETSERECHO 5 1 1",
                    "LISTOFCOMMANDS", "GETVALUE 20 85", "GETVALUESTRUCT 0 85", "GETVALUESTRUCT 20 85 ",
                    "GETVALUESTRUCT 20 85\rBOOT", "getvaluestruct 20 85", "GETVALUESTRUCT 123456 85", "", None, b"BOOT"):
            with self.assertRaises(u.Refused, msg=repr(cmd)):
                u.check(cmd)

    def test_refused_before_any_byte(self):
        s = session()
        with self.assertRaises(u.Refused):
            s.command("SETVALUE 254 85 1")
        self.assertEqual(s.usb.sent, [])


class Parse(unittest.TestCase):
    def test_types(self):
        self.assertEqual(u.parse_struct("20 85:8#0#-8.691#", 20, 85)["value"], -8.691)
        self.assertEqual(u.parse_struct("47 85:29#0#1#", 47, 85)["value"], 1)
        self.assertEqual(u.parse_struct("1 31:10#0#{7#7#OuflexC}", 1, 31)["value"], "OuflexC")
        unknown = u.parse_struct("5 85:2#0#12#", 5, 85)
        self.assertEqual((unknown["type"], unknown["value"]), (2, None))

    def test_rejects_wrong_or_broken_answers(self):
        for line, obj, prop in (("21 85:8#0#1.0#", 20, 85), ("20 86:8#0#1.0#", 20, 85), ("OK", 20, 85),
                                ("1 31:10#0#{8#8#OuflexC}", 1, 31), ("20 85:x#0#1#", 20, 85)):
            with self.assertRaises(u.DeviceError, msg=line):
                u.parse_struct(line, obj, prop)


class Reading(unittest.TestCase):
    def test_identity(self):
        log = []
        info = u.identity(session(record=log.append))
        self.assertEqual((info["description"], info["model"], info["application"], info["platform"]),
                         ("C203", "Ouflex C", "1.5.4", "4.3.4"))
        self.assertEqual((info["firmware"], info["build"], info["hardware"]),
                         ("4.3.4", "Feb 8 2019 12:37:31", "2.0"))
        self.assertNotIn("serial", info)
        self.assertTrue(all(r["ms"] is not None for r in log))

    def test_acquire(self):
        s = session()
        rows = u.acquire(s, u.selected(POINTS, "all"), threading.Event(), lambda *a: None)
        by = {r["address"]: r for r in rows}
        self.assertEqual(len(rows), 5)  # clock point has no native object
        self.assertEqual(by[201]["value"], -8.691)
        self.assertEqual(by[278]["text"], "In use")
        self.assertEqual(by[517]["text"], "No alarm")
        self.assertEqual(by[999]["status"], "ERROR")
        self.assertTrue(all(c.startswith(b"GETVALUESTRUCT ") for c in s.usb.sent))

    def test_quick_selection(self):
        quick = {p["address"] for p in u.selected(POINTS, "quick")}
        self.assertEqual(quick, {201, 209, 278, 517})

    def test_timeout(self):
        s = session()
        s.timeout = 0.05
        s.usb.write = lambda data: s.usb.sent.append(data)  # device stays silent
        with self.assertRaises(TimeoutError):
            s.command("READHWVER")


class ServiceFlow(unittest.TestCase):
    def run_service(self, values):
        class FakeSession(u.Session):
            def __enter__(self):
                self.usb = FakePort(values)
                self.gap = 0
                return self
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "c203.json").write_text(json.dumps(dict(model="C203", version="1.5.4", points=POINTS)))
            with patch.object(u, "Session", FakeSession), \
                 patch.object(u, "ports", lambda: [dict(port="test", title="t")]):
                svc = u.Service(root, root / "data")
                svc.handle("read", dict(mode="all", port="test"))
                svc.job.join(5)
                svc.close()
                return svc.handle("status", {}), svc.handle("result", dict(mode="latest"))

    def test_reads_matching_controller(self):
        state, result = self.run_service(VALUES)
        self.assertEqual(state["error"], "")
        self.assertEqual((result["ok"], result["errors"]), (4, 1))
        self.assertEqual(result["identity"]["application"], "1.5.4")
        self.assertNotIn("serial", json.dumps(result))

    def test_refuses_other_application_version(self):
        values = dict(VALUES)
        values[(1, 12)] = "10#0#{5#5#1.5.3}"
        state, result = self.run_service(values)
        self.assertIn("The map does not fit", state["error"])
        self.assertEqual(result["rows"], [])

    def test_rejects_unknown_port_and_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "c203.json").write_text(json.dumps(dict(model="C203", version="1.5.4", points=POINTS)))
            with patch.object(u, "ports", lambda: []):
                svc = u.Service(root, root / "data")
                with self.assertRaises(ValueError):
                    svc.handle("read", dict(mode="all", port="/dev/cu.other"))
                with self.assertRaises(ValueError):
                    svc.handle("write", {})


if __name__ == "__main__":
    unittest.main()
