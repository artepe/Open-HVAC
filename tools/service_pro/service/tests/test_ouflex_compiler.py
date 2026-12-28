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

    def test_analog_generation(self):
        kind = model.AV
        template = model.Record.decode(kind, binary(kind, 9240584, "Source"))
        data = compiler.variable(template, compiler.AV_START, b"Test.A", 19.5)
        obj = model.Record.decode(kind, data)
        self.assertEqual((obj.name, obj.oid, obj.value), (b"Test.A", compiler.AV_START, 19.5))
        self.assertEqual(struct.unpack_from("<f", obj.priorities()[15][1])[0], obj.value)
        self.assertEqual(template.value, 21)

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
