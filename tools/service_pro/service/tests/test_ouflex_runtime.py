"""The ARM translator, the block runtime and the object checks with a hand-made library. No vendor files."""

import os
import random
import struct
import sys
import unittest
from datetime import datetime
from pathlib import Path

from fake_arm_library import library
from test_ouflex_compiler import synthetic

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_arm as arm
    import ouflex_blocks as blocks
    import ouflex_model as model
    import ouflex_objects as objects
    import ouflex_runtime as runtime
finally:
    sys.path.pop(0)

MASK = 0xFFFFFFFF
# Shifts, flags, conditions, a long multiplication and halfwords: see mixed() for the meaning.
MIXED = b"".join(struct.pack("<I", int(word, 16)) for word in """
e1a02180 e1a03240 e0222003 e2613000 e0520003 e2a00000 41e00000 e0c32190 e0820463 e16d00b2 e0dd10f2 e3c000ff
e1800e21 e1a0f00e""".split())


def mixed(a, b):
    left, right = (a << 3 & MASK) ^ (arm.signed(a) >> 4 & MASK), -b & MASK
    n = left - right & MASK
    negative = n >> 31
    n = n + (left >= right) & MASK
    n = ~n & MASK if negative else n
    product = arm.signed(n) * arm.signed(b)
    low, high = product & MASK, product >> 32 & MASK
    n = low + (high >> 8 | high << 24 & MASK) & MASK
    half = (n & 0xFFFF ^ 0x8000) - 0x8000 & MASK
    return n & ~255 | half >> 28


class MachineTest(unittest.TestCase):
    def machine(self, extra=b"", imports=(), **options):
        machine = arm.Machine({"OSDEP_MEM_Malloc": lambda m, size, *_: m.allocate(size)}, 1 << 20, **options)
        return machine, machine.load(library(extra, imports), "Test")

    def test_loop_and_conditions(self):
        machine, code = self.machine()
        self.assertEqual([machine.call(code["total"], n) for n in (0, 1, 100)], [0, 1, 5050])
        machine.limit = 50
        with self.assertRaisesRegex(arm.ArmError, "did not finish"):
            machine.call(code["total"], 100)

    def test_integer_instructions(self):
        machine, code = self.machine(MIXED)
        numbers = random.Random(1)
        cases = [(0, 0), (1, MASK), (0x80000000, 0x80000000), (0x7FFFFFFF, 1)]
        for a, b in cases + [(numbers.getrandbits(32), numbers.getrandbits(32)) for _ in range(300)]:
            self.assertEqual(machine.call(code["extra"], a, b), mixed(a, b), (a, b))

    def test_odd_addresses(self):
        data = bytes(range(1, 9))
        for mode, loaded, stored in (("correct", 0x05040302, b"\x01\xEF\xBE\xAD\xDE\x06\x07\x08"),
                                     ("turn", 0x01040302, b"\xEF\xBE\xAD\xDE\x05\x06\x07\x08")):
            machine, code = self.machine(odd=mode)
            address = machine.allocate(8)
            machine.write(address, data)
            self.assertEqual(machine.call(code["fetch"], address), 0x04030201)
            self.assertEqual(machine.odd_count, 0)
            self.assertEqual(machine.call(code["fetch"], address + 1), loaded)
            machine.call(code["place"], address + 1, 0xDEADBEEF)
            self.assertEqual(machine.read(address, 8), stored)
            self.assertEqual(machine.odd_count, 2)
        machine, code = self.machine()
        with self.assertRaisesRegex(arm.ArmError, "unaligned"):
            machine.call(code["fetch"], machine.allocate(8) + 2)

    def test_faults_are_errors(self):
        machine, code = self.machine(struct.pack("<I", 0xEF000000))
        for name in ("fetch", "extra"):  # a null pointer and a system call
            with self.assertRaises(arm.ArmError):
                machine.call(code[name], 0)
        with self.assertRaisesRegex(arm.ArmError, "no missing"):
            code["missing"]
        with self.assertRaisesRegex(arm.ArmError, "not an ARM"):
            machine.load(library()[:18] + b"\x03" + library()[19:])
        with self.assertRaisesRegex(arm.ArmError, "unknown address"):
            machine.release(arm.BASE)

    def test_an_unknown_function_fails_only_when_it_is_called(self):
        machine, _ = self.machine(imports=("OSDEP_Unknown",))
        address = next(a for a, name in machine.context["names"].items() if name == "OSDEP_Unknown")
        with self.assertRaisesRegex(arm.ArmError, "OSDEP_Unknown, which is not available"):
            machine.call(address)

    def test_numbers(self):
        self.assertEqual(arm.single(1e300), float("inf"))
        self.assertEqual(arm.to_integer(-2.7, 3), -2 & MASK)
        self.assertEqual(arm.to_integer(float("nan"), 3), 0x80000000)
        self.assertEqual(arm.quotient(-1.0, 0.0), float("-inf"))
        machine = arm.Machine(size=1 << 20)
        self.assertEqual(arm.formatted(machine, b"%d %5.2f%%", iter([7, *struct.unpack("<II", struct.pack("<d", 1.5))[::-1]])),
                         b"7  1.50%")


class BlockTest(unittest.TestCase):
    def files(self, interval=1000):
        files = synthetic("BindingApplication")
        files["primitivetypes/libOumanComponents.Twice.so"] = library()
        soft = [model.Record.softpoint(runtime_id, name, 8, 0).raw
                for runtime_id, name in ((SOURCE, b"App.Source"), (RESULT, b"App.Twice.Output"))]
        files["objects/App/objects/" + model.SOFT] = b"".join(soft)
        files["objects/basicobjects/programobjects/Object67436544"] = \
            files["objects/basicobjects/programobjects/Object67436544"].replace(b"BindingApplication", b"App")
        root = model.ET.Element("applications")
        model.ET.SubElement(root, "number_of_applications").text = "1"
        app = model.ET.SubElement(root, "application", name="App", priority="0", execution_interval=str(interval),
                                  number_of_primitives="1")
        block = model.ET.SubElement(app, "primitive", name="App.Twice", number_of_pins="2",
                                    filename="libOumanComponents.Twice")
        for name, kind, oid in (("A", 0, SOURCE), ("Output", 1, RESULT)):
            model.ET.SubElement(block, "pin", name=name, type=str(kind), object_id=str(oid), property_id="85",
                                arrayindex="4294967295")
        files[model.XML] = model.xml_bytes(root)
        return files

    def test_block(self):
        libraries = runtime.Blocks({"primitivetypes/libOumanComponents.Twice.so": library()})
        kind = libraries.type("Twice")
        self.assertEqual([(p.name, p.direction, runtime.TYPES[p.kind]) for p in kind.pins],
                         [("A", "input", "real"), ("Output", "output", "real"), ("m_Runs", "internal", "unsigned32")])
        first, second = libraries.new("Twice"), libraries.new("Twice")
        for value in (1.25, -3.0, 0.1):
            first.set("A", value)
            first.step()
            self.assertEqual(first.get("Output"), 2 * arm.single(value))
        self.assertEqual((first.get("m_Runs"), second.get("m_Runs")), (3, 0))
        with self.assertRaisesRegex(ValueError, "missing function block"):
            libraries.type("Thrice")
        self.assertEqual(libraries.differences(), {"Twice": ["not in the catalogue"]})

    def test_simulation(self):
        simulation = runtime.Simulation(self.files(interval=500), datetime(2026, 1, 1))
        simulation.write(SOURCE, 10.5)
        simulation.run(2)
        self.assertEqual(simulation.read(RESULT), 21)
        (_, interval, ((block, _, _),)), = simulation.groups
        self.assertEqual((interval, block.get("m_Runs")), (500, 4))


@unittest.skipUnless(os.environ.get("OUFLEX_DEVICE"), "needs private local files")
class OwnLibraryTest(unittest.TestCase):
    """Our own models against the libraries of the user's own application."""

    @classmethod
    def setUpClass(cls):
        cls.files = model.read_files(os.environ["OUFLEX_DEVICE"])[0]

    def value(self, numbers, port):
        if port.type != "real":
            return numbers.randrange(2 if port.type == "binary" else 9)
        value = numbers.choice((port.default, numbers.randint(-2, 9), round(numbers.uniform(0, 100), 1),
                                numbers.uniform(-50, 150)))
        return abs(value) + 1 if port.name in ("OpenTime", "CloseTime") else value

    def test_blocks(self):
        libraries = runtime.Blocks(self.files)
        self.assertEqual(libraries.differences(), {})
        for name in sorted(libraries.data.keys() - blocks.APPROXIMATE):
            with self.subTest(name):
                numbers = random.Random(name)
                pair = libraries.new(name), blocks.Model(name, libraries.clock)
                ports = [p for p in blocks.PORTS[name].values() if p.direction == "input"]
                free = {p.name for p in ports if p.optional and numbers.random() < 0.4}
                for step in range(400):
                    libraries.clock.elapsed += numbers.choice((37, 100, 200, 1000, 5000))
                    for port in ports:
                        if step == 0 or numbers.random() < 0.1:
                            value = self.value(numbers, port)
                            for block in pair:
                                block.set(port.name, value, blocks.UNCONNECTED if port.name in free else 0)
                    for block in pair:
                        block.step()
                    for pin in blocks.PORTS[name]:
                        expected, result = (block.get(pin) for block in pair)
                        self.assertTrue(expected == result or expected != expected and result != result, (step, pin))

    def test_application(self):
        """All points agree except those that depend on a block without an exact model."""
        pair = [runtime.Simulation(self.files, models=models) for models in (False, True)]
        device, numbers = pair[0].device, random.Random(1)
        inputs = {}
        for block, _, way, oid, prop, _ in device.pins:
            inputs.setdefault(block, (set(), set()))[way != runtime.INPUT].add((oid, prop))
        kinds = {name: block.get("filename").removeprefix(blocks.PREFIX) for name, block in device.blocks.items()}
        open_points = set()
        for _ in device.blocks:  # follow the wires from the inexact blocks
            for name, (sources, results) in inputs.items():
                if kinds[name] in blocks.APPROXIMATE or sources & open_points:
                    open_points |= results
        differing = set()
        for _ in range(10):
            for oid in device.objects:
                if oid >> 22 == 0:
                    value, status = round(numbers.uniform(-25, 75), 1), numbers.choice((0, 0, 0, 0, 8))
                    for simulation in pair:
                        simulation.write(oid, value, status=status)
            for simulation in pair:
                simulation.run(6)
            differing |= {key for key, value in pair[0].values.items() if value != pair[1].values[key]}
        self.assertLess(len(open_points), len(pair[0].values) / 10)
        self.assertLessEqual(differing, open_points)


class ObjectFileTest(unittest.TestCase):
    def test_memory_files(self):
        machine, files = arm.Machine(size=1 << 20), objects.Files()
        path, buffer = machine.text(b"a"), machine.allocate(64)
        handle = files.fopen(machine, path, machine.text(b"w"))
        files.fputs(machine, machine.text(b"one\r\ntwo"), handle)
        files.fclose(machine, handle)
        self.assertEqual(files.content, {"a": b"one\r\ntwo"})
        with files.handle(machine, "a") as handle:
            self.assertTrue(files.fgets(machine, buffer, 64, handle))
            self.assertEqual(machine.string(buffer), b"one\r\n")
            self.assertTrue(files.line(machine, buffer, 64, machine.allocate(8), handle))
            self.assertEqual(machine.string(buffer), b"two")
            self.assertEqual((files.fgets(machine, buffer, 64, handle), files.feof(machine, handle)), (0, 1))
            files.fseek(machine, handle, 1, 0)
            self.assertEqual((files.fgetc(machine, handle), files.ftell(machine, handle)), (ord("n"), 2))
        self.assertEqual(files.open, {})
        self.assertEqual(files.rename(machine, path, machine.text(b"b")), 0)
        self.assertEqual(files.remove(machine, path), -1)
        self.assertEqual(files.fopen(machine, path, machine.text(b"r")), 0)

    def test_scan(self):
        machine = arm.Machine(size=1 << 20)
        machine.registers[13] = machine.stack - 64
        a, b = machine.allocate(8), machine.allocate(8)
        self.assertEqual(objects.scan(machine, machine.text(b"!85~G:-1;"), machine.text(b"!%d~%c"), a, b), 2)
        self.assertEqual((machine.word(a), machine.read(b, 1)), (85, b"G"))
        self.assertEqual(objects.scan(machine, machine.text(b"#-2.5;"), machine.text(b"#%f"), a, b), 1)
        self.assertEqual(struct.unpack("<f", machine.read(a, 4)), (-2.5,))
        self.assertEqual(objects.scan(machine, machine.text(b"x"), machine.text(b"#%d"), a, b), 0)

    @unittest.skipUnless(os.environ.get("OUFLEX_FIRMWARE") and os.environ.get("OUFLEX_DEVICE"), "needs private local files")
    def test_own_controller_code(self):
        """Every setting and point that the compiler makes must pass the user's own controller code unchanged."""
        code = objects.ObjectCode(os.environ["OUFLEX_FIRMWARE"], odd="correct")
        device = model.Device(model.read_files(os.environ["OUFLEX_DEVICE"])[0])
        equal, other = code.check_device(device)
        self.assertGreater(equal, len(other))
        setting = model.Record.setting(9240832, b"Test.A", 7.0, b"A", unit="%")
        code.check(setting)
        stored = model.Record.decode(model.AV, code.reload(setting, writes=[(85, 8, 19.5)]))
        self.assertEqual((stored.value, stored.fields()["texts"]), (19.5, [b"A"]))
        code.check(model.Record.setting(21823600, b"Test.B", 1, b"B"))
        for kind in model.CLASSES:
            code.check(model.TextObject.build((kind << 22) + 900, "Test.Name"))
        faulty = bytearray(setting.raw)
        faulty[508:636] = bytes(128)  # the display text whose missing address stopped the bench test
        with self.assertRaises(ValueError):
            code.reload(model.Record.decode(model.AV, bytes(faulty)))


SOURCE, RESULT = 0x20C50800, 0x20C50801

if __name__ == "__main__":
    unittest.main()
