"""Offline checks for C203 (Modbus RTU and COM5 USB) and S203 setting writes."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.ouman_ouflex.ounet import import_ounet
from tools.service_pro.c203 import c203_rtu as rtu
from tools.service_pro.c203 import c203_usb as usb
from tools.service_pro.s203 import s203_usb as s203
from tests.test_c203_usb import FakePort as UsbPort, VALUES

SHIFT = dict(address=720, offset=719, count=2, kind="S32", name="H2 · Parallel shift", enum="",
             mask=0, decimals=1, pointtype=13, min=-15.0, max=15.0, writable=True,
             objectid=254, propertyid=85)
MODE = dict(address=259, offset=258, count=2, kind="S32", name="DHW · Control mode",
            enum="0=Automatic;4=Manual", mask=0, decimals=0, pointtype=12,
            min=-8388608.0, max=8388608.0, writable=True, objectid=246, propertyid=85)
SENSOR = dict(SHIFT, address=201, offset=200, pointtype=6, writable=False, name="Outdoor temperature")


class FakeBus:
    """Register-level stand-in for a C203 on Modbus RTU."""

    def __init__(self, regs):
        self.regs, self.writes = dict(regs), []

    def read(self, offset, count):
        return [self.regs.get(offset + i, 0) for i in range(count)]

    def write(self, offset, words):
        self.writes.append((offset, list(words)))
        for i, w in enumerate(words):
            self.regs[offset + i] = w


class RtuWrites(unittest.TestCase):
    def test_encode_signed_32(self):
        self.assertEqual(rtu.encode(SHIFT, 1.5), [0, 15])
        self.assertEqual(rtu.encode(SHIFT, -2.0), [0xFFFF, 0xFFEC])
        self.assertEqual(rtu.encode(MODE, 4), [0, 4])

    def test_encode_refuses(self):
        for p, v in ((SHIFT, 15.1), (SHIFT, 1.25), (SHIFT, "1"), (MODE, 2), (MODE, 0.5), (SENSOR, 1.0)):
            with self.assertRaises(ValueError, msg=(p["name"], v)):
                rtu.encode(p, v)

    def test_fc16_frame_and_ack(self):
        tx = rtu.write_request(10, 719, [0, 15])
        self.assertEqual(tx[:11].hex(), "0a1002cf0002040000000f")
        self.assertEqual(rtu.crc(tx), 0)
        ack = bytes.fromhex("0a1002cf0002")
        ack += rtu.crc(ack).to_bytes(2, "little")
        rtu.parse_write(ack, 10, 719, 2)
        with self.assertRaises(IOError):
            rtu.parse_write(ack, 10, 720, 2)
        exc = bytes.fromhex("0a9002")
        exc += rtu.crc(exc).to_bytes(2, "little")
        with self.assertRaises(rtu.DeviceException):
            rtu.parse_write(exc, 10, 719, 2)
        for bad in ((10, 719, []), (10, 719, [0] * 5), (10, 719, [70000]), (0, 719, [1])):
            with self.assertRaises(ValueError):
                rtu.write_request(*bad)

    def test_set_point(self):
        bus = FakeBus({719: 0, 720: 0})
        r = rtu.set_point(bus, SHIFT, 1.5, expected=0.0)
        self.assertEqual((r["before"], r["value"]), (0.0, 1.5))
        self.assertEqual(bus.writes, [(719, [0, 15])])

    def test_set_point_checks_current_value(self):
        bus = FakeBus({719: 0, 720: 5})
        with self.assertRaises(ValueError):
            rtu.set_point(bus, SHIFT, 1.5, expected=0.0)
        self.assertEqual(bus.writes, [])

    def test_set_point_detects_failed_readback(self):
        bus = FakeBus({719: 0, 720: 0})
        bus.write = lambda offset, words: None
        with self.assertRaises(IOError):
            rtu.set_point(bus, SHIFT, 1.5, expected=0.0)

    def test_lost_acknowledgement_is_settled_by_the_readback(self):
        for applied in (True, False):
            with self.subTest(applied=applied):
                bus, sent = FakeBus({719: 0, 720: 0}), []
                write = bus.write

                def lost(offset, words):
                    sent.append(words)
                    if applied:
                        write(offset, words)
                    raise TimeoutError("RTU response timeout")
                bus.write = lost
                if applied:
                    self.assertEqual(rtu.set_point(bus, SHIFT, 1.5, expected=0.0)["value"], 1.5)
                else:
                    with self.assertRaisesRegex(IOError, "Readback 0.0 differs.*RTU response timeout"):
                        rtu.set_point(bus, SHIFT, 1.5, expected=0.0)
                self.assertEqual(sent, [[0, 15]])

    def test_a_write_without_a_readback_is_reported_as_unconfirmed(self):
        bus = FakeBus({719: 0, 720: 0})
        read, reads = bus.read, []

        def once(offset, count):
            reads.append(offset)
            if len(reads) > 1:
                raise rtu.BadCRC("CRC error")
            return read(offset, count)
        bus.read = once
        with self.assertRaisesRegex(IOError, "could not be read back.*CRC error"):
            rtu.set_point(bus, SHIFT, 1.5, expected=0.0)
        self.assertEqual((len(bus.writes), len(reads)), (1, 4))

    def test_late_reply_is_dropped_before_the_next_request(self):
        ack = bytes.fromhex("0a1002cf0002")
        ack += rtu.crc(ack).to_bytes(2, "little")
        reply = bytes.fromhex("0a03040000000f")
        reply += rtu.crc(reply).to_bytes(2, "little")

        class Adapter:
            """The acknowledgement comes 0.5 s after the 2 s limit."""
            now, late, data = 0.0, None, b""

            @property
            def in_waiting(self):
                self.arrive()
                return len(self.data)

            def arrive(self):
                if self.late is not None and self.now >= self.late:
                    self.data, self.late = self.data + ack, None

            def write(self, tx):
                if tx[1] == 16:
                    self.late = self.now + 2.5
                else:
                    self.data += reply

            def flush(self):
                pass

            def read(self, size):
                self.arrive()
                self.now += 0.06
                out, self.data = self.data[:size], self.data[size:]
                return out

        usb_port = Adapter()
        reader = rtu.Reader(dict(port="test", bridge=False), 10)
        reader.usb = usb_port
        with patch.object(rtu, "time", SimpleNamespace(monotonic=lambda: usb_port.now)):
            with self.assertRaises(TimeoutError):
                reader.write(719, [0, 15])
            self.assertEqual(reader.read(719, 2), [0, 15])

    def test_unchanged_value_is_not_written(self):
        bus = FakeBus({719: 0, 720: 15})
        rtu.set_point(bus, SHIFT, 1.5, expected=1.5)
        self.assertEqual(bus.writes, [])


class WritablePort(UsbPort):
    def write(self, data):
        cmd = data.decode("ascii").rstrip("\r")
        if cmd.startswith("SETVALUE "):
            usb.check(cmd, write=True)
            self.sent.append(data)
            _, obj, prop, value = cmd.split()
            self.values[(int(obj), int(prop))] = "8#0#%.3f#" % float(value)
            self.out += b"OK\r\n"
        else:
            super().write(data)


class UsbWrites(unittest.TestCase):
    def test_both_transports_require_a_valid_expected_reading(self):
        for expected in [None, False, "0", float("nan"), float("inf")]:
            with self.subTest(expected=expected):
                bus = FakeBus({719: 0, 720: 0})
                session = self.session()
                with self.assertRaises(ValueError):
                    rtu.set_point(bus, SHIFT, 1.5, expected)
                with self.assertRaises(ValueError):
                    usb.set_point(session, SHIFT, 1.5, expected)
                self.assertFalse(bus.writes)
                self.assertFalse(any(c.startswith(b"SET") for c in session.usb.sent))

    def session(self, write=True):
        s = usb.Session("test", gap=0, write=write)
        s.usb = WritablePort({**VALUES, (254, 85): "8#0#0.000#"})
        return s

    def test_allow_list(self):
        self.assertEqual(usb.check("SETVALUE 254 85 1.5", write=True), "SETVALUE 254 85 1.5")
        for bad in ("SETVALUE 254 85 1.5", "FORMAT A", "BOOT", "ERASEPARAMS", "SETKEY 1"):
            with self.assertRaises(usb.Refused):
                usb.check(bad, write=bad != "SETVALUE 254 85 1.5")
        for bad in ("SETVALUE 254 85 1e3", "SETVALUE 254 85 1.5\rBOOT", "SETVALUESTRUCT 254 85 8#0#1#"):
            with self.assertRaises(usb.Refused):
                usb.check(bad, write=True)

    def test_format_value(self):
        self.assertEqual(usb.format_value(SHIFT, 1.5), "1.5")
        self.assertEqual(usb.format_value(MODE, 4), "4")
        for p, v in ((SHIFT, 20), (SHIFT, 1.25), (MODE, 1), (SENSOR, 1.0)):
            with self.assertRaises(ValueError):
                usb.format_value(p, v)

    def test_set_point(self):
        s = self.session()
        r = usb.set_point(s, SHIFT, 1.5, expected=0.0)
        self.assertEqual((r["before"], r["value"]), (0.0, 1.5))
        self.assertIn(b"SETVALUE 254 85 1.5\r", s.usb.sent)

    def test_unclear_reply_is_settled_by_the_readback(self):
        for reply, applied in (("???", True), ("", True), ("ERROR", False)):
            with self.subTest(reply=reply):
                s = self.session()
                s.timeout = 0.05
                port, write = s.usb, s.usb.write

                def odd(data):
                    if not data.startswith(b"SETVALUE"):
                        return write(data)
                    if applied:
                        write(data)
                    else:
                        port.sent.append(data)
                    port.out = bytearray(reply.encode() + b"\r\n") if reply else bytearray()
                port.write = odd
                if applied:
                    self.assertEqual(usb.set_point(s, SHIFT, 1.5, expected=0.0)["value"], 1.5)
                else:
                    with self.assertRaisesRegex(IOError, "Readback 0.0 differs.*ERROR"):
                        usb.set_point(s, SHIFT, 1.5, expected=0.0)
                self.assertEqual(sum(c.startswith(b"SET") for c in port.sent), 1)

    def test_read_session_cannot_write(self):
        s = self.session(write=False)
        with self.assertRaises(usb.Refused):
            usb.set_point(s, SHIFT, 1.5, expected=0.0)
        self.assertFalse(any(c.startswith(b"SET") for c in s.usb.sent))

    def test_flagged_usb_response_blocks_write(self):
        s = self.session()
        s.usb.values[(254, 85)] = "8#1#0.000#"
        with self.assertRaises(usb.DeviceError):
            usb.set_point(s, SHIFT, 1.5, expected=0.0)
        self.assertFalse(any(c.startswith(b"SET") for c in s.usb.sent))

    def test_current_value_mismatch(self):
        s = self.session()
        with self.assertRaises(ValueError):
            usb.set_point(s, SHIFT, 1.5, expected=2.0)
        self.assertFalse(any(c.startswith(b"SET") for c in s.usb.sent))


class ChangeLog(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name, "writes.jsonl")

    def entries(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def test_entry_is_written_before_the_command(self):
        bus, seen = FakeBus({719: 0, 720: 0}), []
        write = bus.write

        def spy(offset, words):
            seen.extend(self.entries())
            write(offset, words)
        bus.write = spy
        rtu.journaled(self.path, dict(address=720, written=1.5),
                      lambda sending: rtu.set_point(bus, SHIFT, 1.5, 0.0, sending))
        first, settled = self.entries()
        self.assertEqual(seen, [first])
        self.assertEqual((first["before"], first["value"], first["result"]), (0.0, None, "unknown"))
        self.assertEqual((settled["id"], settled["value"], settled["result"]), (first["id"], 1.5, "ok"))

    def test_lost_connection_stays_in_the_log(self):
        bus = FakeBus({719: 0, 720: 0})
        read = bus.read

        def unplugged(offset, words):
            bus.read = bus.write
            raise OSError("Device not configured")
        bus.write = unplugged
        with self.assertRaisesRegex(OSError, "could not be read back"):
            rtu.journaled(self.path, dict(address=720), lambda sending: rtu.set_point(
                bus, SHIFT, 1.5, 0.0, sending))
        bus.read = read
        settled = self.entries()[-1]
        self.assertEqual((settled["before"], settled["result"]), (0.0, "unknown"))
        self.assertIn("Device not configured", settled["error"])

    def test_refused_and_unchanged_values_are_not_logged(self):
        bus = FakeBus({719: 0, 720: 0})
        with self.assertRaises(ValueError):
            rtu.journaled(self.path, {}, lambda sending: rtu.set_point(bus, SHIFT, 1.5, 9.0, sending))
        rtu.journaled(self.path, {}, lambda sending: rtu.set_point(bus, SHIFT, 0.0, 0.0, sending))
        self.assertFalse(self.path.exists())

    def test_nothing_is_sent_without_a_log(self):
        bus = FakeBus({719: 0, 720: 0})
        with self.assertRaises(OSError):
            rtu.journaled(Path(self.temp.name), {}, lambda sending: rtu.set_point(
                bus, SHIFT, 1.5, 0.0, sending))
        self.assertEqual(bus.writes, [])


class S203Set(unittest.TestCase):
    def setUp(self):
        from tests.test_s203_usb import FakePort
        self.port = FakePort({(459, 85): 4.0}, limits={(459, 85): (0.5, 5.0)})
        self.con = s203.Console(self.port, write=True, gap=0)
        points = json.loads((Path(__file__).resolve().parents[1] /
                             "tools/service_pro/s203/s203.json").read_text(encoding="utf-8"))["points"]
        self.points = {(p["object"], p["property"]): p for p in points}

    def test_map_writables(self):
        writable = [p for p in self.points.values() if s203.writable(p)]
        self.assertGreater(len(writable), 250)
        self.assertFalse(s203.writable(self.points[(21, 85)]))  # outdoor sensor

    def test_set_keeps_value(self):
        p = self.points[(459, 85)]
        r = s203.set_value(self.con, p, "3.5", "4.0")
        self.assertTrue(r["ok"])
        self.assertEqual(self.port.values[(459, 85)], 3.5)

    def test_lost_or_refused_reply_is_settled_by_the_readback(self):
        p, cmd = self.points[(459, 85)], self.con.cmd

        def lost(command, timeout=3.0):
            reply = cmd(command, timeout)
            return "" if command.startswith("SETVALUE") else reply
        self.con.cmd = lost
        result = s203.set_value(self.con, p, "3.5", "4.0")
        self.assertEqual((result["ok"], result["reply"], result["after"]), (True, "", "3.500"))
        self.port.limits[(459, 85)] = (3, 5)  # The controller can be stricter than the map.
        self.con.cmd = cmd
        result = s203.set_value(self.con, p, "1", "3.5")
        self.assertEqual((result["ok"], result["reply"], result["after"]), (False, "ERROR", "3.500"))
        self.assertEqual(sum(c.startswith(b"SET") for c in self.port.sent), 2)

    def test_unplugged_during_the_write_is_reported_and_logged(self):
        p, write, log = self.points[(459, 85)], self.port.write, []

        def unplugged(data):
            if data.startswith(b"SETVALUE"):
                self.port.write = unplugged_for_good
                raise OSError("Device not configured")
            write(data)

        def unplugged_for_good(data):
            raise OSError("Device not configured")
        self.port.write = unplugged
        self.con.log = SimpleNamespace(write=log.append, flush=lambda: None)
        result = s203.set_value(self.con, p, "3.5", "4.0")
        self.assertEqual((result["ok"], result["after"]), (False, None))
        self.assertIn("unconfirmed", result["warning"])
        self.assertIn("SETVALUE 459 85 3.5", log[-1])

    def test_set_refuses_out_of_map_range_before_sending(self):
        p = self.points[(459, 85)]
        with self.assertRaises(ValueError):
            s203.set_value(self.con, p, "9", "4.0")
        self.assertFalse(any(c.startswith(b"SET") for c in self.port.sent))


OUNET = """<?xml version="1.0"?>
<controllertemplate name="EK1" version="1.0" type="Modbus" addressindexstart="1"><groups><group name="g">
<point name="Outdoor" pointid="a" pointtype="6" registertype="Holding" addressformat="S16" addressindex="201" decimals="1" scaling="10" min="-50" max="130"/>
<point name="Parallel shift" pointid="b" pointtype="13" registertype="Holding" addressformat="S16" addressindex="301" decimals="1" scaling="10" min="-15" max="15"/>
<point name="Control mode" pointid="c" pointtype="12" registertype="Holding" addressformat="U16" addressindex="302" enum="0=Automatic;1=Manual" decimals="0" scaling="0"/>
</group></groups></controllertemplate>"""


class OuflexOunetControls(unittest.TestCase):
    def test_settings_become_controls(self):
        doc = import_ounet(OUNET, firmware="2.3.3")
        by = {p["name"]: p for p in doc["points"]}
        self.assertEqual((by["Outdoor"]["entity"], by["Outdoor"]["access"]), ("sensor", "R"))
        self.assertEqual((by["Parallel shift"]["entity"], by["Parallel shift"]["access"]), ("number", "RW"))
        self.assertEqual((by["Control mode"]["entity"], by["Control mode"]["access"]), ("select", "RW"))
        self.assertNotIn("imported_permissions_only", doc)


if __name__ == "__main__":
    unittest.main()
