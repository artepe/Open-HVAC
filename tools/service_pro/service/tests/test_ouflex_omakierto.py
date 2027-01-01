"""Exercise the OmaKierto bench graph using only the local block models."""

import sys
import unittest
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_blocks as blocks
    import ouflex_omakierto as heat
finally:
    sys.path.pop(0)


class OmaKiertoTest(unittest.TestCase):
    def scan(self, outdoor, radiator, floor, trim=0, summer_at=18):
        inputs = dict(Outdoor=outdoor, RadiatorWater=radiator, FloorWater=floor, Trim=trim, SummerAt=summer_at)
        self.assertEqual(inputs.keys(), heat.INPUTS.keys())
        self.assertTrue(inputs.keys().isdisjoint(heat.CONSTANTS))
        values = {**heat.CONSTANTS, **inputs}
        types = dict.fromkeys(values, "real")
        clock = blocks.Clock()
        for name, kind, sources in heat.BLOCKS:
            self.assertNotIn(name, values)
            model = blocks.Model(kind, clock)
            ports = blocks.PORTS[kind]
            pins = [p for p in ports.values() if p.direction == "input"]
            self.assertLessEqual(len(sources), len(pins), name)
            for pin, source in zip(pins, sources):
                self.assertEqual(types[source], pin.type, f"{name}.{pin.name}")
                model.set(pin.name, values[source])
            for pin in pins[len(sources):]:
                self.assertTrue(pin.optional, f"{name}.{pin.name}")
                model.set(pin.name, pin.default, blocks.UNCONNECTED)
            model.step()
            values[name] = model.Output
            types[name] = ports["Output"].type
        self.assertEqual(types["Summer"], "binary")
        return (values["RadiatorTarget"], values["FloorTarget"], values["Summer"],
                values["RadiatorValve"], values["FloorValve"])

    def test_weather_curves_and_valve_gains(self):
        self.assertEqual(self.scan(-10, 52, 29), (53, 30.5, 0, 10, 30))
        self.assertEqual(self.scan(0, 42, 27), (43, 28, 0, 10, 20))
        self.assertEqual(self.scan(0, 43, 28), (43, 28, 0, 0, 0))

    def test_trim_and_target_limits(self):
        self.assertEqual(self.scan(0, 42, 27.5, trim=-5), (38, 23, 0, 0, 0))
        self.assertEqual(self.scan(0, 42, 27.5, trim=5), (48, 33, 0, 60, 100))
        self.assertEqual(self.scan(-30, 59, 34, trim=5), (60, 35, 0, 10, 20))
        self.assertEqual(self.scan(25, 10, 10, trim=-5), (22, 20, 1, 0, 0))

    def test_valves_saturate_independently(self):
        self.assertEqual(self.scan(0, 30, 35), (43, 28, 0, 100, 0))
        self.assertEqual(self.scan(0, 55, 20), (43, 28, 0, 0, 100))

    def test_summer_at_threshold_overrides_both_valves(self):
        self.assertEqual(self.scan(15.5, 24, 22, summer_at=16), (27.5, 24.125, 0, 35, 42.5))
        self.assertEqual(self.scan(16, 24, 22, summer_at=16), (27, 24, 1, 0, 0))
        self.assertEqual(self.scan(16, 24, 22, summer_at=18), (27, 24, 0, 30, 40))

    def test_build_rejects_an_unrecognized_backup(self):
        with self.assertRaisesRegex(ValueError, "Oma EK1 TESTI"):
            heat.build({heat.model.XML: b"<applications/>"})

    def test_panel_and_internal_wiring(self):
        from unittest.mock import patch
        from xml.etree import ElementTree as ET

        root = ET.Element("applications")
        ET.SubElement(root, "number_of_applications").text = "0"
        files = {heat.ANALOG: b""}
        with patch.object(blocks, "library", return_value=b""):
            ids = heat.emit_group(files, root)
        group = ET.fromstring(files[heat.model.XML]).find("application")
        self.assertEqual(group.get("name"), heat.NAME)
        self.assertEqual(len(group), len(heat.BLOCKS))
        outputs = set()
        internal = set(ids.values()) - set(heat.INPUTS.values())
        for primitive, (name, kind, sources) in zip(group, heat.BLOCKS):
            self.assertEqual(primitive.get("name"), "OmaKierto." + name)
            self.assertEqual(primitive.get("filename"), blocks.PREFIX + kind)
            inputs = []
            for pin in primitive:
                oid = int(pin.get("object_id"))
                if pin.get("type") == "1":
                    self.assertIn(oid, internal)
                    self.assertNotIn(oid, outputs)
                    outputs.add(oid)
                elif oid:
                    inputs.append(oid)
            self.assertEqual(inputs, [ids[source] for source in sources])
        self.assertEqual(outputs, internal - {ids[key] for key in heat.CONSTANTS})
        self.assertEqual({row.oid for row in heat.model.unpack_objects(heat.SOFT, files[heat.SOFT])}, internal)

        menu = heat.TextObject.build(heat.MAIN, "Main", items=[heat.model.reference(i) for i in range(1, 10)],
                                     labels=[str(i) for i in range(1, 10)], formats=["{PT=2{"] * 9)
        heat.emit_page(files, menu, ids)
        links = heat.TextObject.parse(files[heat.CONFIG + str(heat.MAIN)]).fields()
        self.assertEqual(links["labels"], [heat.TITLE.encode()] + [str(i).encode() for i in range(1, 10)])
        self.assertEqual(int(links["items"][0][1]), heat.PAGE)
        page = heat.TextObject.parse(files[heat.CONFIG + str(heat.PAGE)]).fields()
        self.assertEqual([int(item[1]) for item in page["items"]], [ids[k] for _, k, _ in heat.ROWS])
        editable = {int(item[1]) for item, fmt in zip(page["items"], page["formats"]) if fmt.startswith(b"{PT=3{")}
        self.assertEqual(editable, set(heat.INPUTS.values()))
        records = heat.model.unpack_objects(heat.ANALOG, files[heat.ANALOG])
        self.assertEqual({row.oid: row.fields()["value"] for row in records}, {ids["Trim"]: 0, ids["SummerAt"]: 18})
