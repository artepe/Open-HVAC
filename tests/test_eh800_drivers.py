"""The Home Assistant and Service Pro drivers against one simulated EH-800 shell.

Both drivers talk to the same controller, so both must pass the same reply checks. No serial port
is opened and no real time passes: the shell and the drivers share a simulated clock.
"""
import importlib
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from custom_components.ouman_eh800 import ouman as home_assistant

SERVICE = Path(__file__).resolve().parents[1] / "tools" / "service_pro" / "service"
sys.path.append(str(SERVICE))
service = importlib.import_module("drivers.ouman.eh800")
import ouman_usb  # noqa: E402
from eh800_tool import EH800  # noqa: E402

UNITS = ["C"] * 14 + ["%", "%"] + ["C"] * 8 + ["%", "%", "C", "dig"]
MEASUREMENTS = [f"{i}.5 {unit}" for i, unit in enumerate(UNITS)]
SOH, EOT, ACK, NAK = 1, 4, 6, 0x15


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Shell:
    """A serial port with the EH-800 shell behind it. `faults` change the next replies in order."""

    def __init__(self, clock, faults=()):
        self.clock = clock
        self.values = {54: ("L1_MENOVEDEN_MINIMIRAJA", 50, 950, 200),
                       134: ("L1_HIENOSAATO_VESI", 65496, 40, 0),
                       400: ("LASKURI", 0, 65535, 40000)}
        self.faults = list(faults)
        self.sent = []
        self.buffer = b""

    def __call__(self, *args, timeout=1.0, **kwargs):
        self.timeout = timeout
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.buffer = b""

    @property
    def in_waiting(self):
        return len(self.buffer)

    def read(self, size=1):
        if not self.buffer:
            self.clock.now += self.timeout
        out, self.buffer = self.buffer[:size], self.buffer[size:]
        return out

    def line(self, prop):
        name, low, high, value = self.values[prop]
        return f"PROPERTY({prop}):'{name}'({low}-{high}) = {value}\r\n"

    def write(self, data):
        command = data.decode("latin1").strip()
        self.sent.append(command)
        reply = "Unknown command\r\nB:\\>"
        if command == "MEASUREMENTS":
            reply = "\r\n".join(MEASUREMENTS) + "\r\n"
        elif match := re.fullmatch(r"(GET|SET) PROPERTY (\d+)(?: (-?\d+))?", command):
            prop = int(match[2])
            if match[1] == "SET":  # clamps to the range, except when the minimum is negative
                name, low, high, _ = self.values[prop]
                value = int(match[3]) & 0xFFFF
                self.values[prop] = (name, low, high, min(max(value, low), high) if low < high else value)
            reply = self.line(prop)
        fault = self.faults.pop(0) if self.faults else None
        if isinstance(fault, Exception):
            raise fault
        self.buffer += (fault(reply) if fault else reply).encode("latin1")

    def sets(self):
        return [c for c in self.sent if c.startswith("SET")]


def lost(reply):
    return ""


def garbled(reply):
    return "PROP?RTY\r\n"


def other(reply):
    return "PROPERTY(84):'L1_HUONEKOMPENSOINTI'(1-150) = 60\r\n"


def late(reply):
    return other(reply) + reply


def cut(reply):
    """One line of the list arrives damaged."""
    return reply.replace("8.5 C\r\n", "8.\r\n", 1)


class DriverCase(unittest.TestCase):
    module = None

    def hub(self, faults=()):
        clock = Clock()
        self.shell = Shell(clock, faults)
        for target, name, value in ((self.module.serial, "Serial", self.shell),
                                    (self.module, "time", clock), (ouman_usb, "time", clock)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return self.module.OumanUSB(f"/dev/fake-{self.id()}")


class SharedChecks:
    def test_complete_measurement_list(self):
        rows = self.hub().measurements()
        self.assertEqual(len(rows), 28)
        self.assertEqual((rows[8], rows[27]), ((8.5, "C"), (27.5, "dig")))

    def test_damaged_measurement_list_is_read_again(self):
        self.assertEqual(self.hub([cut, lost]).measurements()[9], (9.5, "C"))
        self.assertEqual(self.shell.sent, ["MEASUREMENTS"] * 3)

    def test_a_lost_line_never_shifts_the_names(self):
        with self.assertRaisesRegex(RuntimeError, "27 of 28"):
            self.hub([cut] * 3).measurements()

    def test_reply_for_another_property_is_not_used(self):
        for faults, commands in (([other], 2), ([late], 1)):
            with self.subTest(faults=faults):
                self.assertEqual(self.value(self.hub(faults).get_property(54)), 200)
                self.assertEqual(len(self.shell.sent), commands)
        with self.assertRaises(RuntimeError):
            self.hub([other] * 3).get_property(54)

    def test_cut_number_is_not_used(self):
        hub = self.hub([lambda reply: reply.replace("200\r\n", "20x\r\n")])
        self.assertEqual(self.value(hub.get_property(54)), 200)

    def test_set_is_sent_once_whatever_the_reply(self):
        for fault in (None, lost, garbled, other, OSError("unplugged")):
            with self.subTest(fault=fault):
                hub = self.hub()
                self.shell.faults = [None] * self.reads_before_set + [fault]
                try:
                    self.write(hub, 54, 300, 200)
                except RuntimeError as err:
                    self.assertRegex(str(err), "unconfirmed")
                self.assertEqual(self.shell.sets(), ["SET PROPERTY 54 300"])
                self.assertEqual(self.shell.values[54][3], 300)


class HomeAssistantDriver(SharedChecks, DriverCase):
    module = home_assistant
    reads_before_set = 1

    def value(self, reply):
        return reply[4]

    def write(self, hub, prop, value, expected):
        return hub.property(prop, value, expected)


class ServiceDriver(SharedChecks, DriverCase):
    module = service
    reads_before_set = 0

    def value(self, reply):
        return reply["value"]

    def write(self, hub, prop, value, expected):
        return hub.set_property(prop, value)

    def test_readback_decides_the_result(self):
        for fault in (lost, garbled, other, OSError("unplugged")):
            with self.subTest(fault=fault):
                self.assertEqual(self.hub([fault]).set_property(54, 300)["value"], 300)
        with self.assertRaises(service.Unconfirmed):
            self.hub([lost] * 4).set_property(54, 300)
        self.assertEqual(self.shell.sets(), ["SET PROPERTY 54 300"])

    def test_negative_values(self):
        hub = self.hub()
        self.assertEqual(hub.set_property(134, -40),
                         dict(id=134, name="L1_HIENOSAATO_VESI", min=-40, max=40, value=-40))
        self.assertEqual(hub.get_property(134)["value"], -40)
        # A large value in an ordinary range is not negative.
        self.assertEqual(hub.get_property(400)["value"], 40000)
        self.assertEqual(service.signed_range(-40, 40, 65516), (-40, 40, -20))
        self.assertEqual(service.signed_range(None, None, 65516), (None, None, 65516))


class Files(Shell):
    """The shell's XModem side: `script` is what it sends, one item per byte sequence it accepts."""

    def __init__(self, clock, script=(), answers=()):
        super().__init__(clock)
        self.script, self.answers = list(script), list(answers)
        self.received = []

    def write(self, data):
        if data == b"\r\n":
            return
        if data.startswith(b"UPLOAD"):
            self.sent.append(data)
        elif data.startswith(b"DOWNLOAD"):
            self.sent.append(data)
            self.buffer += self.script.pop(0)
        elif data in (b"C", bytes([ACK]), bytes([NAK])):
            if self.script:
                self.buffer += self.script.pop(0)
        else:
            self.received.append(data)
            self.buffer += self.answers.pop(0) if self.answers else bytes([ACK])


def block(number, payload):
    crc = ouman_usb.crc16(payload)
    return bytes([SOH, number, 255 - number]) + payload + bytes([crc >> 8, crc & 255])


class FileTransfer(DriverCase):
    module = service
    A, B = b"A" * 128, b"B" * 128

    def files(self, **kwargs):
        hub = self.hub()
        self.clock = self.shell.clock
        self.shell = Files(self.clock, **kwargs)
        patcher = mock.patch.object(service.serial, "Serial", self.shell)
        patcher.start()
        self.addCleanup(patcher.stop)
        return hub

    def test_repeated_block_is_stored_once(self):
        end = bytes([EOT])
        hub = self.files(script=[block(1, self.A), block(1, self.A), block(2, self.B), end])
        self.assertEqual(hub._download_once("set_bg.bmp"), self.A + self.B)

    def test_silence_ends_the_transfer(self):
        hub = self.files(script=[block(1, self.A)])
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            hub._download_once("set_bg.bmp")
        self.assertLess(self.clock.now, 20)

    def test_refused_file_is_not_retried(self):
        hub = self.files()
        with mock.patch.object(self.shell, "write", side_effect=lambda data: self.shell.sent.append(data) or
                               setattr(self.shell, "buffer", b"File not uploadable\r\n")):
            with self.assertRaisesRegex(RuntimeError, "refused"):
                hub.download_from_device("secret.dat")
        self.assertEqual(sum(b"UPLOAD" in c for c in self.shell.sent), 1)

    def test_upload_waits_for_the_receiver_and_for_the_end(self):
        # A 'C' in a message is not a start; a second 'C' is not an answer to a block; the first
        # EOT is refused, as receivers may do.
        hub = self.files(script=[b"Creating file\r\nCC"], answers=[b"C" + bytes([ACK]), bytes([NAK]), bytes([ACK]),
                                                                   bytes([NAK]), bytes([ACK])])
        out = hub.upload_to_device("set_bg.bmp", self.A + self.B)
        self.assertEqual((out["blocks"], out["acknowledged"]), (2, True))
        self.assertEqual(self.shell.received, [block(1, self.A), block(2, self.B), block(2, self.B),
                                               bytes([EOT]), bytes([EOT])])

    def test_upload_without_a_start_sends_no_data(self):
        hub = self.files(script=[b"Cannot open file\r\n"])
        with self.assertRaisesRegex(RuntimeError, "Cannot open file"):
            hub.upload_to_device("set_bg.bmp", self.A)
        self.assertEqual(self.shell.received, [])


class ToolWrites(DriverCase):
    """The change log and undo of the Service Pro page, through the real driver."""
    module = service

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        hub = self.hub()
        self.tool = EH800(folder.name)
        self.tool._dev = lambda d: hub

    def set(self, value, expected=200, prop=54):
        return self.tool.handle("set", dict(id=prop, value=value, expected=expected, authorized=True))

    def undo(self, entry):
        return self.tool.handle("undo", dict(undo=entry["id"], authorized=True))

    def test_write_needs_the_value_the_user_saw(self):
        for body in (dict(expected=None), dict(expected=190), dict(value=""), dict(value=None), dict(value="nan"),
                     dict(value="300.5"), dict(value=49), dict(value=951)):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.set(**{"value": 300, **body})
        self.assertEqual(self.shell.sets(), [])
        self.assertEqual(self.tool.changes(), [])
        self.assertEqual(self.set(200)["result"], "unchanged")
        self.assertEqual(self.shell.sets(), [])

    def test_write_and_undo(self):
        entry = self.set("300")
        self.assertEqual((entry["previous"], entry["readback"], entry["result"]), (200, 300, "ok"))
        back = self.undo(entry)
        self.assertEqual((back["readback"], back["undo_of"]), (200, entry["id"]))
        self.assertEqual(len(self.tool.changes()), 2)
        self.assertEqual(self.tool.handle("changes", {})["changes"][0]["unit"], "°C")

    def test_undo_never_overwrites_a_newer_change(self):
        entry = self.set(300)
        self.set(400, expected=300)
        with self.assertRaisesRegex(ValueError, "changed after"):
            self.undo(entry)
        self.assertEqual(self.shell.values[54][3], 400)

    def test_lost_connection_leaves_an_entry_that_can_be_undone(self):
        self.shell.faults = [None, lost, OSError("unplugged")]
        with self.assertRaisesRegex(RuntimeError, "Check the controller"):
            self.set(300)
        entry, = self.tool.changes()
        self.assertEqual((entry["previous"], entry["written"], entry["readback"], entry["result"]),
                         (200, 300, None, "unknown"))
        shown, = self.tool.handle("changes", {})["changes"]
        self.assertEqual((shown["scale"], shown["unit"]), (0.1, "°C"))
        self.assertEqual(self.undo(entry)["readback"], 200)

    def test_nothing_is_sent_when_the_change_log_cannot_be_written(self):
        self.tool.journal = self.tool.dir / "missing" / "changes.jsonl"
        with self.assertRaises(OSError):
            self.set(300)
        self.assertEqual(self.shell.sets(), [])

    def test_original_outside_the_range_is_reported(self):
        name, low, high, _ = self.shell.values[54]
        self.shell.values[54] = (name, low, high, 20)
        entry = self.set(300, expected=20)
        self.assertIn("cannot be restored", entry["note"])
        with self.assertRaisesRegex(ValueError, "cannot be restored"):
            self.undo(entry)
        self.assertEqual(self.shell.values[54][3], 300)

    def test_negative_setting(self):
        entry = self.set(-15, expected=0, prop=134)
        self.assertEqual((entry["readback"], entry["result"]), (-15, "ok"))
        self.assertEqual(self.undo(entry)["readback"], 0)
        with self.assertRaisesRegex(ValueError, "-40–40"):
            self.set(-41, expected=0, prop=134)

    def test_catalog_shows_negative_values(self):
        ini = ("[L1_HIENOSAATO_VESI]//134\nvalue=65516\nmin_value=65496\nmax_value=40\n"
               "[LASKURI]//400\nvalue=40000\nmin_value=0\nmax_value=65535\n")
        with mock.patch.object(service.OumanUSB, "objects_ini", return_value=ini):
            items = {i["id"]: i for g in self.tool.handle("catalog", {})["groups"] for i in g["items"]}
        self.assertEqual([items[134][k] for k in ("value", "min", "max", "kind")], [-20, -40, 40, "setting"])
        self.assertEqual(items[400]["value"], 40000)

    def test_cut_log_line_is_skipped(self):
        self.set(300)
        with self.tool.journal.open("a") as file:
            file.write('{"id": "x", "kind": "prop')
        self.assertEqual(len(self.tool.changes()), 1)


if __name__ == "__main__":
    unittest.main()
