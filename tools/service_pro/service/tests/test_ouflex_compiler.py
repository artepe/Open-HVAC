"""Synthetic fixtures only. No controller or vendor binaries required."""

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_compiler as compiler
    import ouflex_model as model
    import ouflex_studio as studio
finally:
    sys.path.pop(0)


def example():
    return dict(schema=1, name="InternalSum", variables={"B": 11, "A": 7},
                blocks=[dict(name="Total", op="Add", inputs=["A", "B"])])


def binary(kind, oid, name):
    size, cls = model.LAYOUT[kind]
    data = bytearray(size)
    struct.pack_into("<I128sI", data, 0, oid, name.encode(), cls)
    if kind == model.AV:
        struct.pack_into("<fff", data, 286, 21, 100, 0)
        struct.pack_into("<If", data, 478, 2, 21)
    elif kind == model.SOFT:
        struct.pack_into("<H", data, 146, 8)
    return bytes(data)


class CompilerTest(unittest.TestCase):
    def test_graph(self):
        graph = example()
        graph["blocks"].insert(0, dict(name="Other", op="Add", inputs=["Total", "B"]))
        order, ids, result = compiler.validate(graph)
        self.assertEqual(order[0], ("Total", "Add", "A", "B"))
        self.assertEqual(len(set(ids.values())), 4)
        self.assertEqual(result["Other"], 29)
        self.assertEqual(studio.run(dict(action="simulate", graph=graph))["simulated"], result)

    def test_arithmetic(self):
        graph = example()
        graph["blocks"][0]["op"] = "Subtract"
        graph["blocks"].append(dict(name="Product", op="Multiply", inputs=["Total", "B"]))
        self.assertEqual(compiler.validate(graph)[2]["Product"], -44)

    def test_invalid_graphs(self):
        for changes in (dict(name="../x"), dict(schema=True), dict(variables={"A": None, "B": 0}),
                        dict(output=1), dict(variables={"A": True, "B": 11}),
                        dict(variables={"A": 99, "B": 11}), dict(variables={"A": float("nan"), "B": 11})):
            with self.subTest(changes), self.assertRaises(ValueError):
                compiler.validate({**example(), **changes})
        for changes in (dict(op="Output"), dict(inputs=["Total", "B"]), dict(inputs=["unknown", "A"]),
                        dict(name="A"), dict(name="a"), dict(inputs=["A"]), dict(pin=1)):
            graph = example()
            graph["blocks"][0].update(changes)
            with self.subTest(changes), self.assertRaises(ValueError):
                compiler.validate(graph)
        with self.assertRaises(ValueError):
            json.loads('{"schema":1,"schema":1}', object_pairs_hook=compiler.unique_keys)

    def test_text_round_trip(self):
        data = b"!75~N:0;\r\n{0;\r\n#12;\r\n!77~I:-1;\r\n!77~I:1;\r\n{0;\r\n#\xe4;\r\n#;"
        obj = model.TextObject.parse(data)
        self.assertEqual(obj.oid, 12)
        self.assertEqual(obj.encode(), data)
        with self.assertRaises(ValueError):
            obj.scalar(77)
        with self.assertRaises(ValueError):
            model.TextObject.parse(b"#orphan;")

    def test_record_round_trip(self):
        for kind, (length, cls) in model.LAYOUT.items():
            raw = binary(kind, cls << 22, "Test")
            self.assertEqual(len(raw), length)
            self.assertEqual(model.unpack_objects(kind, raw)[0].encode(), raw)
            with self.assertRaises(ValueError):
                model.unpack_objects(kind, raw[:-1])
            with self.assertRaises(ValueError):
                model.unpack_objects(kind, b"\0" * len(raw))

    def test_settings(self):
        obj = model.Record.setting(compiler.AV_START, b"Test.A", 19.5, "Lämpö".encode(), unit="°C", maximum=60)
        fields = obj.fields()
        self.assertEqual((obj.name, obj.oid, obj.value), (b"Test.A", compiler.AV_START, 19.5))
        self.assertEqual((fields["maximum"], fields["unit"], fields["persistent"], fields["writer"]), (60, 62, 1, 255))
        self.assertEqual((fields["text_count"], fields["texts"], fields["code"]), (1, ["Lämpö".encode()], b"Test.A"))
        self.assertEqual([t for t, _ in obj.priorities()], [0] * 15 + [2])
        self.assertEqual(struct.unpack_from("<f", obj.priorities()[15][1])[0], obj.value)
        self.assertEqual(model.Record.build(model.AV, **fields).raw, obj.raw)
        switch = model.Record.setting(5 << 22, b"Test.On", 1, b"On")
        self.assertEqual((switch.kind, switch.value, switch.priorities()[15][0]), (model.BV, 1, 1))
        self.assertEqual(model.Record.build(model.BV, **switch.fields()).raw, switch.raw)
        for bad in (dict(value=61, maximum=60), dict(value=float("nan")), dict(text=b""), dict(text=b"x" * 128),
                    dict(name=b""), dict(unit="mile"), dict(oid=1), dict(oid=5 << 22, value=2)):
            with self.subTest(bad), self.assertRaises(ValueError):
                model.Record.setting(**{**dict(oid=compiler.AV_START, name=b"Test.A", value=1, text=b"A"), **bad})
        with self.assertRaisesRegex(ValueError, "unknown fields"):
            model.Record.build(model.AV, colour=1)

    def test_residue_is_not_a_difference(self):
        obj = model.Record.setting(compiler.AV_START, b"Test.A", 1, b"A")
        raw = bytearray(obj.raw)
        raw[146:158] = b"\xAA" * 12
        self.assertEqual(obj.differences(bytes(raw)), [])
        raw[286] ^= 1
        self.assertEqual(obj.differences(bytes(raw)), [286])

    def test_empty_display_texts_are_found(self):
        files = synthetic("BindingApplication")
        good = model.Record.setting(compiler.AV_START, b"Test.A", 1, b"A")
        bad = bytearray(model.Record.setting(compiler.AV_START + 1, b"Test.B", 1, b"B").raw)
        bad[508:636] = bytes(128)
        path = "objects/basicobjects/processobjects/" + model.AV
        device = model.Device({**files, path: good.raw})
        self.assertEqual((device.empty_texts(), device.check_values()), (set(), {model.AV: 1}))
        device = model.Device({**files, path: good.raw + bytes(bad)})
        self.assertEqual(device.empty_texts(), {compiler.AV_START + 1})
        with self.assertRaisesRegex(ValueError, "display texts"):
            device.check_values()

    def test_studio_cannot_skip_isolation(self):
        for action in ("preflight", "deploy"):
            with self.assertRaisesRegex(ValueError, "isolation"):
                studio.run(dict(action=action, graph=example(), factory="", ek1="", output="", bench=False))

    def test_reject_links(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "objects").symlink_to(path)
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                model.read_files(path)

    def test_generated_graph_in_memory(self):
        # Exercise the entire generator using a small, deliberately synthetic donor.
        factory = synthetic("BindingApplication")
        donor = synthetic("HeatingControl")
        with patch.multiple(compiler, FACTORY_XML=model.digest(factory[model.XML]),
                            EK1_XML=model.digest(donor[model.XML]),
                            OPERATIONS={"Add": (*compiler.OPERATIONS["Add"][:2], model.digest(donor[compiler.ADD]))}):
            files, report = compiler.generate(example(), factory, donor)
            self.assertEqual(report["physical_pins"], 0)
            self.assertEqual(report["simulated"]["Total"], 18)
            device = model.Device(files)
            self.assertEqual(device.audit(), report["generated"])
            catalog = device.catalog()
            self.assertEqual(len(catalog["pins"]), 10)
            self.assertEqual(len(catalog["objects"]), len(device.objects))
            self.assertEqual(device.objects[compiler.PROGRAM].name, b"InternalSum")
            self.assertEqual([p[3] for p in device.pins if p[3]], [9240832, 9240833, 549783552])
            self.assertEqual(device.objects[549783552].name, b"InternalSum.Total.Output")
            self.assertEqual([device.objects[i].fields()["texts"] for i in (9240832, 9240833)], [[b"A"], [b"B"]])
            self.assertNotIn(b"BindingApplication", b"".join(files.values()))
            self.assertEqual(device.objects[17629184].scalar(85), b"0")
            self.assertEqual(model.Device(factory).objects[17629184].scalar(85), b"1")
            with tempfile.TemporaryDirectory() as temp:
                output = Path(temp) / "build"
                with patch.object(compiler, "read_files", side_effect=[(factory,), (donor,), (files,)]):
                    compiler.build(example(), "factory", "donor", output)
                self.assertEqual(model.read_files(output / "Device")[0], files)
                manifest = json.loads((output / "build.json").read_text())
                self.assertEqual(manifest["generated"]["hashes"], model.manifest(files))


def clock_graph():
    return dict(schema=2, name="ClockSum", variables={"Seconds": "clock.second", "Offset": 7.25},
                blocks=[dict(name="Total", op="Add", inputs=["Seconds", "Offset"])])


class TextObjectTest(unittest.TestCase):
    def test_every_class(self):
        for kind, layout in model.CLASSES.items():
            with self.subTest(kind):
                obj = model.TextObject.build((kind << 22) + 7, "Test.Name")
                self.assertEqual((obj.oid, obj.name), ((kind << 22) + 7, b"Test.Name"))
                self.assertEqual(int(obj.scalar(79)), model.DECLARED.get(kind, kind))
                self.assertEqual(len(obj.properties), len(layout.split()))
                self.assertEqual(model.TextObject.parse(obj.encode()), obj)
                self.assertEqual(model.TextObject.build(obj.oid, obj.name, **obj.fields()), obj)

    def test_values(self):
        alarm = model.TextObject.build(9 << 22, "Pump", texts=["Pumppu ei käy"], condition=(65, 5, 5, 11, 1, 1),
                                       source=model.reference(549781957), usage=1024)
        text = alarm.encode().decode()
        self.assertIn("!586~I:1;\r\n{0;\r\n#Pumppu ei käy;", text)
        self.assertIn("!78~T:0;\r\n{0;\r\n#106;\r\n#549781957;\r\n#85;\r\n#4294967295;", text)
        self.assertEqual(alarm.fields()["condition"], (b"65", b"5", b"5", b"11", b"1", b"1"))
        output = model.TextObject.build(1 << 22, "AO", value=2.5)
        self.assertEqual((output.scalar(85), output.one(87).rows[15]), (b"2.5000", (15, [b"2", b"0.0000"])))
        schedule = model.TextObject.build(17 << 22, "Week", value=("O", 1), targets=[model.reference(549781957)])
        self.assertEqual((schedule.one(85).tag, schedule.scalar(85), schedule.one(54).extent), ("O", b"1", 1))
        self.assertEqual((schedule.one(174).tag, schedule.one(174).rows, schedule.one(543).extent), ("0", [], -1))
        week = [model.changes((22, 30, 0), (6, 0, 1))] * 5 + [model.changes()] * 2
        schedule = model.TextObject.build(17 << 22, "Week", value=("A", 0), week=week)
        self.assertEqual([len(row) for _, row in schedule.one(604).rows], [13] * 5 + [1] * 2)
        self.assertEqual(b"|".join(schedule.one(604).rows[0][1]), b"2|6|0|0|0|A|1|22|30|0|0|A|0")
        with self.assertRaisesRegex(ValueError, "time of day"):
            model.changes((24, 0, 1))

    def test_refused(self):
        for values in (dict(description="a;b"), dict(description="a\nb"), dict(colour=1), dict(labels=["x"]),
                       dict(value=1.5), dict(priorities=[("0",)] * 3)):
            with self.subTest(values), self.assertRaises(ValueError):
                model.TextObject.build(4 << 22, "Relay", **values)
        with self.assertRaisesRegex(ValueError, "no layout"):
            model.TextObject.build(8 << 22, "Device")


class SoftpointTest(unittest.TestCase):
    def test_from_fields(self):
        for kind, value, word in [(8, -9.75, -975), (8, 21474836.47, 2147483647),
                                  (8, -21474836.48, -2147483648), (29, 1, 1), (10, b"Units", 0)]:
            with self.subTest(kind=kind, value=value):
                point = model.Record.softpoint(compiler.SOFT_START, b"Internal", kind, value)
                self.assertEqual(len(point.raw), 280)
                self.assertEqual(struct.unpack_from("<4H", point.raw, 140), (0, 255, 5, kind))
                self.assertEqual(struct.unpack_from("<i", point.raw, 276), (word,))
                self.assertEqual(point.stored_text if kind == 10 else point.stored_scalar, value)
                self.assertEqual(point.reconstruct_softpoint().raw, point.raw)
        buffer = model.Record.softpoint(compiler.SOFT_START, b"History", 8, 1.25, field140=1, field142=12)
        self.assertEqual(buffer.reconstruct_softpoint().raw, buffer.raw)
        for kind, value in [(8, True), (8, 0.001), (8, 21474836.48), (8, -21474836.49), (29, 2),
                            (10, b"t\0"), (10, b"x" * 128), (2, 0)]:
            with self.subTest(kind=kind, value=value), self.assertRaises(ValueError):
                model.Record.softpoint(compiler.SOFT_START, b"Bad", kind, value)

    def test_clock_constraints(self):
        graph = clock_graph()
        for bad in (42, "clock.second", True, float("nan"), -0.001, -101):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compiler.validate({**graph, "variables": {**graph["variables"], "Offset": bad}})
        for bad in (60, -1, True):
            with self.assertRaises(ValueError):
                compiler.simulate(graph, bad)
        with self.assertRaises(ValueError):
            compiler.validate({**graph, "schema": 1})
        for action in ("preflight", "deploy"):
            with self.assertRaisesRegex(ValueError, "offline"):
                studio.run(dict(action=action, graph=graph, bench=True, factory="", ek1="", output=""))

    def setUp(self):
        self.factory = synthetic("BindingApplication")
        self.lib = "primitivetypes/libOumanComponents.DateTime.so"
        self.donor = {compiler.ADD: self.factory[compiler.ADD], self.lib: self.factory[compiler.ADD] + b"clock"}
        operations = {op: (*spec[:2], model.digest(self.donor[compiler.ADD]))
                      for op, spec in compiler.OPERATIONS.items()}
        for name in ("Multiply", "Subtract"):
            self.donor[f"primitivetypes/libOumanComponents.{name}.so"] = self.donor[compiler.ADD]
        patcher = patch.multiple(compiler, FACTORY_XML=model.digest(self.factory[model.XML]),
                                 CLOCK_HASH=model.digest(self.donor[self.lib]), OPERATIONS=operations)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_clock_files_only(self):
        graph = clock_graph()
        simulation = studio.run(dict(action="simulate", graph=graph, second=59))
        self.assertEqual(simulation["simulated"]["Total"], 66.25)
        files, report = compiler.generate(graph, self.factory, self.donor)
        self.assertEqual(report["physical_pins"], 0)
        self.assertEqual(report["verification"]["seconds"], 60)
        device = model.Device(files)
        self.assertEqual(len(device.pins), 17)
        self.assertEqual(device.check_softpoints(), {"records": 9, "tables": 1, "types": {8: 9}})
        bad = {**files, self.lib: self.donor[self.lib] + b"bad"}
        with self.assertRaisesRegex(ValueError, "manifest"):
            compiler.verify_tree(bad, hashes=report["generated"]["hashes"])
        self.assertEqual(len(device.tables["objects/ClockSum/objects/" + model.SOFT]), 9)
        self.assertFalse(any(path.endswith(model.AV) for path in files))
        self.assertEqual(device.objects[report["ids"]["Offset"]].stored_word, 725)
        self.assertEqual(device.objects[report["ids"]["Total"]].stored_word, 0)
        self.assertEqual(compiler.verify_tree(files)["cycle"], [{"ClockSum.Total": s + 7.25} for s in range(60)])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for sub, inputs in (("factory", self.factory), ("donor", self.donor)):
                for path, data in inputs.items():
                    dest = root / sub / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
            folder = root / "donor" / "primitivetypes"
            self.assertEqual(set(compiler.local_donor(graph, folder)), {compiler.ADD, self.lib})
            response = studio.run(dict(action="compile", graph=graph, factory=root / "factory",
                                       ek1=folder, output=root / "build"))
            self.assertEqual(response["cycle"], [{"Total": s + 7.25} for s in range(60)])
            self.assertEqual(model.read_files(root / "build" / "Device")[0], files)
            (root / "donor" / self.lib).unlink()
            with self.assertRaisesRegex(ValueError, "DateTime"):
                compiler.local_donor(graph, root / "donor")
        with self.assertRaisesRegex(ValueError, "DateTime"):
            compiler.generate(graph, self.factory, {**self.donor, self.lib: b"incorrect"})

    def test_static_chain(self):
        graph = dict(schema=2, name="Math", variables={"A": -1.25, "B": 2},
                     blocks=[dict(name="Out", op="Multiply", inputs=["Diff", "B"]),
                             dict(name="Diff", op="Subtract", inputs=["A", "B"])])
        files, _ = compiler.generate(graph, self.factory, self.donor)
        self.assertNotIn(self.lib, files)
        self.assertNotIn(compiler.ADD, files)
        self.assertEqual(compiler.verify_tree(files)["cycle"][0], {"Math.Diff": -3.25, "Math.Out": -6.5})

    def test_reject_inconsistent_serialized_graph(self):
        files, report = compiler.generate(clock_graph(), self.factory, self.donor)
        root = model.ET.fromstring(files[model.XML])
        clock, add = root.find("application")
        ids = report["ids"]
        wiring = [("ClockSum.Total", "Add", ids["Seconds"], ids["Offset"], ids["Total"])]
        # Reversing two Add inputs would be invisible in the arithmetic results.
        add[0].set("object_id", str(ids["Offset"]))
        add[1].set("object_id", str(ids["Seconds"]))
        with self.assertRaisesRegex(ValueError, "connections"):
            compiler.verify_tree({**files, model.XML: model.xml_bytes(root)}, wiring=wiring)
        add[1].set("object_id", clock[0].get("object_id"))
        with self.assertRaisesRegex(ValueError, "unavailable input"):
            compiler.verify_tree({**files, model.XML: model.xml_bytes(root)})
        add[1].set("object_id", str(compiler.PROGRAM))
        with self.assertRaises(ValueError):
            compiler.verify_tree({**files, model.XML: model.xml_bytes(root)})
        path = "objects/ClockSum/objects/" + model.SOFT
        table = bytearray(files[path])
        struct.pack_into("<i", table, 7 * 280 + 276, 724)
        with self.assertRaisesRegex(ValueError, "differs at second 0"):
            compiler.verify_tree({**files, path: bytes(table)}, expected=[{"ClockSum.Total": 7.25}] * 60)
        with self.assertRaisesRegex(ValueError, "constants"):
            compiler.verify_tree({**files, path: bytes(table)}, constants={ids["Offset"]: ("ClockSum.Offset", 7.25)})
        table[139] = 1
        with self.assertRaisesRegex(ValueError, "reconstruction"):
            model.Device({**files, path: bytes(table)}).check_softpoints()
        table[139] = 0
        table[140] = 1
        with self.assertRaisesRegex(ValueError, "layout"):
            compiler.verify_tree({**files, path: bytes(table)})


def synthetic(name):
    def obj(oid, label, extra=""):
        return (f"!75~N:0;\n{{0;\n#{oid};\n!77~I:0;\n{{0;\n#{label};\n"
                f"!79~O:0;\n{{0;\n#{oid >> 22};\n" + extra).encode()

    def row(oid, width):
        return (str(oid) + ";0" * (width - 1) + "\n").encode()

    et = model.ET
    root = et.Element("applications")
    et.SubElement(root, "number_of_applications").text = "1"
    app = et.SubElement(root, "application", name=name, priority="0", execution_interval="1000",
                        number_of_primitives="1")
    block = et.SubElement(app, "primitive", name=name + ".Add2", filename="libOumanComponents.Add",
                          number_of_pins="10")
    for port in ["A", *[f"B{i}" for i in range(1, 9)], "Output"]:
        et.SubElement(block, "pin", name=port, object_id="0", type=str(int(port == "Output")),
                      property_id="0", arrayindex="4294967295")
    files = {
        model.XML: model.xml_bytes(root),
        model.BOARD: b"Header;OUMANIO;0035;\n" + b"".join(row(i, 19) for i in sorted(compiler.OUTPUTS))
        + row(compiler.PROGRAM, 19) * 19,
        model.MAP: b"Header;0130;\n" + b"0;0;0;0;0;1;3;0;632;1;0\n" * 130,
        "configurations/modbus/DUMMY.txt": b"Header;DUMMY;0000;\n",
        "configurations/modbus2/DUMMY.txt": b"Header;DUMMY;0000;\n",
        "objects/basicobjects/programobjects/Object67436544": obj(compiler.PROGRAM, name),
        "objects/basicobjects/configurationobjects/Object592248832":
            obj(model.UNIT, "Bus", "!677~A:0;\n{0;\n#1;\n"),
        compiler.ADD: b"\x7fELF\x01\x01" + b"\0" * 12 + b"\x28\x00",
    }
    for oid in compiler.OUTPUTS:
        props = "!87~Q:16;\n" + "".join(f"{{{i};\n#0;\n" for i in range(16))
        props += "".join(f"!{i}~O:0;\n{{0;\n#{int(i == 85)};\n" for i in (85, 104, 111, 81, 553))
        files[f"objects/basicobjects/processobjects/Object{oid}"] = obj(oid, "Test", props)
    if name == "HeatingControl":
        files["objects/basicobjects/processobjects/" + model.AV] = binary(model.AV, 9240584, "Source")
        files["objects/HeatingControl/objects/" + model.SOFT] = binary(model.SOFT, 549781688, "Output")
    return files
