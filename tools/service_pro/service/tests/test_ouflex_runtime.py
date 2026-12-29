"""The ARM translator, the block runtime and the object checks with a hand-made library. No vendor files."""

import os
import random
import struct
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fake_arm_library import library
from test_ouflex_compiler import synthetic

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_arm as arm
    import ouflex_base as base
    import ouflex_blocks as blocks
    import ouflex_model as model
    import ouflex_objects as objects
    import ouflex_runtime as runtime
finally:
    sys.path.pop(0)

MASK = 0xFFFFFFFF
SOURCE, RESULT, START = 0x20C50800, 0x20C50801, runtime.START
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


class AlarmEngine:
    """The alarm engine of the user's own controller, with alarm entries made by hand."""
    # Places in one alarm entry of the engine's list.
    NEXT, OID, KIND, RULE, WANTED, STATE, ACKED, TYPE, VALUE, CHANGED = 0, 4, 8, 0x10, 0x18, 0x34, 0x37, 0x1CC, 0x1D4, 0x1F0
    PHASE, COMMAND, IN_USE = 0x205, 0x20D, 0x20E
    TABLE, RUNNING, LIST = 0x1CC58, 0xEC, 0xF8  # the library's address table, and what it knows of the engine

    def __init__(self, folder):
        self.code = objects.ObjectCode(folder, odd="correct")
        self.machine, self.entries, self.tick = self.code.machine, {}, None
        names = "open close write read getpid OSDEP_Msleep TIMINGMANAGER_UnRegisterTimerTick OSDEP_MUTEX_lock " \
                "OSDEP_MUTEX_unlock OSDEP_MUTEX_init OSDEP_THREAD_schedule OSDEP_THREAD_create OSDEP_THREAD_exit"
        self.machine.hosts.update({name: lambda *_: 0 for name in names.split()})
        self.library = self.machine.load(self.code.read("lib/runtime/libalarmeventengine.so"), "engine")
        services = {0x04: self.request, 0x74: self.timer, **{place: lambda *_: 0 for place in (0x08, 0x0C, 0x54, 0x94, 0xAC)}}
        table = self.machine.allocate(256)
        self.machine.write(table, bytes(256))
        for place, service in services.items():
            self.machine.write(table + place, struct.pack("<I", self.machine.host(f"service {place:#x}", service)))
        self.machine.call(self.library["RegisterModule"], 0x1000, table)
        self.machine.write(self.machine.word(self.library.base + self.TABLE + self.RUNNING), b"\1")

    @staticmethod
    def request(machine, _kind, _zero, number, *_):
        machine.write(number, struct.pack("<I", 7))
        return 0

    def timer(self, _machine, _module, interval, callback, *_):
        self.interval, self.tick = interval & 0xFFFF, callback
        return 0

    def add(self, oid, entry, leave):
        m, new, wanted = self.machine, self.machine.allocate(0x240), self.machine.allocate(4)
        first = m.word(self.library.base + self.TABLE + self.LIST)
        m.write(new, bytes(0x240))
        m.write(wanted, b"\1")
        for place, form, *values in ((self.NEXT, "I", m.word(first)), (self.OID, "IH", oid, 65), (self.RULE, "IHH", 65, entry, leave),
                                     (self.WANTED, "IHHI", 1, 1, 0, wanted), (self.ACKED, "B", 0xE0), (self.TYPE, "I", 29),
                                     (self.PHASE, "B", 255), (self.IN_USE, "BB", 1, 1)):
            m.write(new + place, struct.pack("<" + form, *values))
        m.write(first, struct.pack("<I", new))
        self.entries[oid] = new

    def set(self, oid, value):
        self.machine.write(self.entries[oid] + self.VALUE, struct.pack("<I", value))
        self.machine.write(self.entries[oid] + self.CHANGED, b"\2")

    def acknowledge(self, oid):
        self.machine.write(self.entries[oid] + self.COMMAND, b"\1")

    def state(self, oid):
        return tuple(self.machine.read(self.entries[oid] + place, 1)[0] for place in (self.STATE, self.ACKED))


class ServiceObjectTest(unittest.TestCase):
    """Alarm and schedule objects in the simulation."""
    POINT, ALARM, SCHEDULE = SOURCE, base.CARD_ALARM + 1, base.ROUTING + 10

    def simulation(self, *, entry=2, leave=1, start=datetime(2026, 1, 12, 5, 59)):
        package = base.base()
        package.put("point", model.Record.softpoint(self.POINT, b"App.Source", 29, 0), "App")
        package.alarm(self.ALARM, "App.Alarm", "Test", model.reference(self.POINT), entry=entry, leave=leave, group="App")
        week = [model.changes((6, 0, 1), (22, 30, 0))] * 5 + [model.changes()] * 2  # Monday first
        package.add("schedule", self.SCHEDULE, "App.Schedule", usage=16384, texts=["Test"], value=("A", 0),
                    schedule_default=("A", 0), week=week)
        package.block(package.group("App", 100), "App.Not", "Not", {"Input": (self.POINT, 85)})
        return runtime.Simulation(package.build()[0], start, models=True)

    def test_an_alarm_waits_and_is_acknowledged(self):
        trial, times = self.simulation(), []
        trial.write(self.POINT, 1)
        state = None
        for tenth in range(1, 301):
            if tenth in (170, 220):
                trial.write(self.POINT, tenth == 220)
            if tenth == 160:
                trial.write(self.ALARM, 1, prop=runtime.COMMAND)
            trial.run(0.1)
            now = trial.read(self.ALARM, runtime.EVENT), trial.read(self.ALARM, runtime.ACKED)
            if now != state:
                state = now
                times.append((tenth / 10, *now))
        # The first turn 10.8 s after the start begins the delay of 2 s. It is over on the turn at 13.05 s, and the
        # next turn at 13.5 s changes the state. The later changes follow in the same way.
        self.assertEqual(times, [(0.1, 0, 255), (13.5, 2, 127), (16.2, 2, 255), (18.9, 0, 223), (24.8, 2, 95)])
        self.assertEqual(trial.read(self.ALARM, runtime.COMMAND), 0)

    def test_a_schedule_keeps_its_last_change(self):
        for start, value in ((datetime(2026, 1, 12, 5, 59, 59), 0), (datetime(2026, 1, 12, 6), 1), (datetime(2026, 1, 13, 5), 0),
                             (datetime(2026, 1, 16, 22, 29), 1), (datetime(2026, 1, 18, 12), 0)):
            self.assertEqual(self.simulation(start=start).read(self.SCHEDULE), value, start)
        trial = self.simulation()
        trial.run(59)
        self.assertEqual(trial.read(self.SCHEDULE), 0)
        trial.run(1)
        self.assertEqual(trial.read(self.SCHEDULE), 1)

    def test_no_change_in_the_week_gives_the_default(self):
        obj = model.TextObject.build(self.SCHEDULE, "S", week=[model.changes()] * 7, schedule_default=("G", 21.5))
        self.assertEqual(runtime.Schedule(obj).value(START), 21.5)
        obj = model.TextObject.build(self.SCHEDULE, "S", week=[model.changes((0, 0, 1))] + [model.changes()] * 6)
        self.assertEqual(runtime.Schedule(obj).value(datetime(2026, 1, 18, 23)), 1)  # six days later

    @unittest.skipUnless(os.environ.get("OUFLEX_FIRMWARE"), "needs private local files")
    def test_own_alarm_engine(self):
        for seed in (1, 2, 3):
            numbers, engine, alarms = random.Random(seed), AlarmEngine(os.environ["OUFLEX_FIRMWARE"]), {}
            for oid in range(1, 13):
                entry, leave = numbers.choice((0, 0, 1, 2, 5, 10)), numbers.choice((0, 1, 3, 5))
                engine.add(oid, entry, leave)
                alarms[oid] = runtime.Alarm(0, 0xE0, entry, leave)
            self.assertEqual(engine.interval, runtime.Alarm.TURN)
            values, begin = dict.fromkeys(alarms, 0), datetime(2026, 1, 1)
            for now in range(engine.interval, 2000 * engine.interval, engine.interval):
                for oid, alarm in alarms.items():
                    if numbers.random() < 0.06:
                        values[oid] ^= 1
                        engine.set(oid, values[oid])
                        alarm.notice(bool(values[oid]))
                    if seed > 1 and now > 11_000 and numbers.random() < 0.01:
                        engine.acknowledge(oid)
                        alarm.command = True
                engine.code.now = begin + timedelta(milliseconds=now)
                engine.machine.call(engine.tick, engine.interval)
                if now >= runtime.Alarm.FIRST:
                    any(alarm.turn(now) for alarm in reversed(alarms.values()))  # the engine begins from the newest
                self.assertEqual({oid: engine.state(oid) for oid in alarms},
                                 {oid: (alarm.state, alarm.acked) for oid, alarm in alarms.items()}, (seed, now))

    @unittest.skipUnless(os.environ.get("OUFLEX_FIRMWARE"), "needs private local files")
    def test_own_schedule_code(self):
        code, numbers = objects.ObjectCode(os.environ["OUFLEX_FIRMWARE"], odd="correct"), random.Random(1)
        for _ in range(150):
            week = [self.day(numbers) for _ in range(7)]
            obj = model.TextObject.build(self.SCHEDULE, "S", texts=["S"], week=week, schedule_default=("A", 9))
            code.now = datetime(2026, 1, 1) + timedelta(seconds=numbers.randrange(86400 * 365))
            theirs = objects.Object.from_file(code, 17, obj.encode()).read(85)
            self.assertEqual(theirs[1], runtime.Schedule(obj).value(code.now), (code.now, week))

    @staticmethod
    def day(numbers):
        times = {(numbers.randrange(24), numbers.choice((0, 15, 59))) for _ in range(numbers.choice((0, 0, 1, 3)))}
        return model.changes(*((*time, numbers.randrange(5)) for time in sorted(times)))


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


if __name__ == "__main__":
    unittest.main()
