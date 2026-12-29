"""The engineering session of Studio: editing, trial and checks of folders. No vendor files and no network."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_app as app
    import ouflex_workbench as workbench
finally:
    sys.path.pop(0)

THREE = SERVICE.parents[2] / "docs/ouman/ouflex/compiler/three-circuits.json"


def example():
    bench = workbench.Workbench()
    return bench, bench.open(THREE.read_text(encoding="utf-8"))


def find(state, name):
    return next(block for group in state["groups"] for block in group["blocks"] if block["name"] == name)


class EditingTest(unittest.TestCase):
    def test_a_design_is_made_step_by_step(self):
        bench = workbench.Workbench()
        self.assertEqual(bench.state()["problems"], [dict(where="Main", message="the group has no blocks")])
        for change in (dict(op="add_point", section="sensors", name="Outdoor"), dict(op="set", name="Outdoor", key="unit", value="°C"),
                       dict(op="add_point", section="settings", name="Limit"), dict(op="set", name="Limit", key="value", value=16),
                       dict(op="add_block", type="LessThan", group="Main", x=10.4, y=20, name="Cold")):
            state = bench.edit(**change)
        self.assertEqual((state["made"], state["summary"]), ("Cold", None))
        self.assertEqual(state["problems"], [dict(where="Cold", message="nothing is connected to the block")])
        bench.edit("connect", target="Cold.A", source="Outdoor")
        state = bench.edit("connect", target="Cold.B", source="Limit")
        self.assertEqual((state["problems"], state["summary"]["unused"]), ([], ["Cold"]))
        state = bench.edit("add_point", section="outputs", source="Cold.Output", name="Pump")
        self.assertEqual((state["summary"]["unused"], state["summary"]["physical"], state["changed"], state["undo"]), ([], 0, True, True))
        self.assertEqual(find(state, "Cold")["outputs"], [dict(pin="Output", type="binary", point="Pump")])
        other = workbench.Workbench()
        self.assertEqual(other.open(state["text"])["text"], state["text"])
        self.assertFalse(other.state()["changed"])
        bench.start()
        bench.put("Outdoor", 5)
        self.assertEqual(bench.run(2)["values"]["Pump"], 1)

    def test_a_wrong_wire_is_refused(self):
        bench, before = example()
        for target, source, message in (("L1Control.SetPoint", "HeatingOn", "HeatingOn is on/off, but the input needs a number"),
                                        ("L1Control.SetPoint", "Outdor", "there is no Outdor. Did you mean Outdoor?"),
                                        ("L1Control.Setpoint", "Outdoor", "Pid has no input Setpoint. Did you mean SetPoint?"),
                                        ("L1Control.P", 0, "this input must stay above zero"), ("L9.P", 1, "there is no block L9")):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message.replace("?", r"\?")):
                bench.edit("connect", target=target, source=source)
        self.assertEqual(bench.state(), before)
        # A loop is a mistake of the whole group, so it is shown and not refused.
        state = bench.edit("connect", target="L1Control.Feedback", source="L1Motor.Output")
        self.assertIn("a loop: ", state["problems"][0]["message"])
        with self.assertRaisesRegex(ValueError, "correct the problems"):
            bench.start()

    def test_undo_and_redo(self):
        bench, first = example()
        second = bench.edit("set", name="L1P", key="value", value=70)
        self.assertEqual((second["undo"], second["redo"], second["changed"]), (True, False, True))
        self.assertEqual(bench.undo()["text"], first["text"])
        self.assertFalse(bench.state()["changed"])
        self.assertEqual(bench.undo(redo=True)["text"], second["text"])
        self.assertFalse(bench.mark_saved()["changed"])
        bench.undo()
        bench.edit("set", name="L1P", key="value", value=80)
        with self.assertRaisesRegex(ValueError, "nothing to redo"):
            bench.undo(redo=True)

    def test_a_new_name_reaches_every_reference(self):
        bench, before = example()
        files = {path: len(data) for path, data in bench.application.files.items()}
        for name, new in (("L1Supply", "RadSup"), ("L1Control", "RadPid"), ("L1RoomUse", "RoomUse"), ("L1Curve", "RadCurve"), ("L1PumpAlarm", "PumpFault"),
                          ("L1Valve", "RadValve"), ("L1Night", "NightRad")):
            state = bench.edit("rename", name=name, new=new)
            self.assertEqual(state["problems"], [])
            self.assertNotRegex(state["text"], rf'"~?{name}[".]')
        self.assertEqual({path: len(data) for path, data in bench.application.files.items()}.keys(), files.keys())
        self.assertEqual([p["name"] for p in state["points"]][1], "RadSup")  # the order and so the registers stay
        bench.edit("rename_page", name="L1", new="Radiators")
        state = bench.edit("rename_group", name="Radiators", new="Rad")
        self.assertEqual((state["problems"], state["groups"][1]["name"]), ([], "Rad"))
        for name, message in (("rad", "is in use"), ("OUTDOOR", "is in use")):
            with self.assertRaisesRegex(ValueError, message):
                bench.edit("rename", name="L2Supply", new="RadSup" if name == "rad" else name)
        self.assertEqual(find(bench.edit("rename", name="RadPid", new="radpid"), "radpid")["type"], "Pid")

    def test_removing_and_copying(self):
        bench, before = example()
        state = bench.edit("remove", names=["L1Return", "SeasonMode"])  # a point without wires, and one that a block needs
        self.assertNotRegex(state["text"], "L1Return|SeasonMode")
        self.assertEqual(state["problems"], [])
        bench.undo()
        state = bench.edit("remove", names=["L1Room"])  # the only source of a block, and a row with a rule on a menu page
        self.assertEqual([p["where"] for p in state["problems"]], ["L1RoomWatch"])
        bench.undo()
        state = bench.edit("remove", names=["L1Motor"])
        self.assertEqual({p["where"] for p in state["problems"]}, {"L1Valve"})
        self.assertIn("Feedback", find(state, "L1Control")["hidden"])
        self.assertEqual(bench.undo()["text"], before["text"])
        copied = bench.edit("duplicate", names=["L1Control", "L1Motor"])
        self.assertEqual(copied["made"], ["L1Control2", "L1Motor2"])
        control, motor = (find(copied, name) for name in copied["made"])
        self.assertEqual(next(i for i in control["inputs"] if i["pin"] == "Feedback")["text"], f"~{motor['name']}.Output")
        self.assertEqual(next(i for i in motor["inputs"] if i["pin"] == "Input")["text"], f"{control['name']}.Output")
        self.assertEqual(next(i for i in control["inputs"] if i["pin"] == "SetPoint")["text"], "L1Setpoint")
        self.assertEqual(copied["problems"], [])
        state = bench.edit("regroup", names=copied["made"], group="AlarmOutput")
        self.assertEqual([b["name"] for b in state["groups"][4]["blocks"]][-2:], copied["made"])

    def test_groups_and_pages(self):
        bench, _ = example()
        self.assertEqual(bench.edit("add_group", name="HotWater")["made"], "HotWater2")
        state = bench.edit("set_group", name="HotWater2", key="interval", value=500)
        self.assertEqual((state["groups"][-1]["interval"], state["problems"][0]["message"]), (500, "the group has no blocks"))
        self.assertEqual(bench.edit("remove_group", name="HotWater2")["problems"], [])
        bench.edit("add_page", name="Service", title="Service|Huolto")
        state = bench.edit("set_page", name="Service", key="rows", value=["Outdoor", {"page": "L1"}])
        self.assertEqual((state["problems"], state["summary"]["pages"]), ([], 51))
        self.assertEqual([row["label"] for row in bench.screen()["rows"]][:5], ["Overview", "Floor heating L2", "Hot water", "Service", "System settings"])
        self.assertEqual(bench.edit("remove_page", name="Service")["summary"]["pages"], 50)
        self.assertEqual(bench.edit("set_design", key="title", value="Test")["title"], "Test")
        for change in (dict(op="run"), dict(op="set_page", name="L1", key="name", value="X"), dict(op="add_block", type="PID", group="Common"),
                       dict(op="set", name="Nothing", key="unit"), dict(op="add_point", section="values")):
            with self.assertRaises(ValueError):
                bench.edit(**change)

    def test_blocks_get_places_without_overlap(self):
        bench, state = example()
        measures = bench.catalog()["measures"]
        for group in state["groups"]:
            boxes = {b["name"]: (b["x"], b["y"], measures["head"] + measures["row"] * (len(b["inputs"]) + len(b["outputs"]) + bool(b["hidden"])))
                     for b in group["blocks"]}
            for name, (x, y, height) in boxes.items():
                for other, (x2, y2, _) in boxes.items():
                    self.assertFalse(name != other and abs(x - x2) < measures["width"] and y <= y2 < y + height, (name, other))
            for block in group["blocks"]:
                for wire in block["inputs"]:
                    if wire["kind"] == "same round":
                        self.assertLess(boxes[wire["source"].split(".")[0]][0], block["x"], (wire, block["name"]))
        orders = [b["order"] for b in state["groups"][1]["blocks"]]
        self.assertEqual(sorted(orders), list(range(1, len(orders) + 1)))
        moved = bench.edit("move", places={"L1Control": [5, 7]})
        self.assertEqual((find(moved, "L1Control")["x"], find(moved, "L1Control")["y"]), (5, 7))
        self.assertEqual(find(bench.tidy("Radiators"), "L1Control")["x"], find(state, "L1Control")["x"])

    def test_the_kinds_of_wires(self):
        bench, state = example()
        control = {wire["pin"]: wire for wire in find(state, "L1Control")["inputs"]}
        self.assertEqual((control["SetPoint"]["kind"], control["SetPoint"]["text"]), ("same round", "L1Setpoint"))
        self.assertEqual((control["P"]["kind"], control["Feedback"]["kind"], control["Min"]["kind"], control["D"]["text"]), ("point", "previous round", "constant", "0"))
        state = bench.edit("connect", target="L1Control.D")
        self.assertEqual(next(w for w in find(state, "L1Control")["inputs"] if w["pin"] == "D")["kind"], "default")

    def test_an_unfinished_file_can_be_opened(self):
        bench = workbench.Workbench()
        design = dict(schema=3, name="Half", groups=[dict(name="Main", interval=1000, blocks=[dict(name="A", type="Ad"), dict(name="B", type="Add", inputs=dict(A="A.Output"))])])
        state = bench.open(json.dumps(design))
        self.assertEqual([b["name"] for b in state["groups"][0]["blocks"]], ["A", "B"])
        self.assertEqual(find(state, "B")["inputs"][0]["kind"], "wrong")
        self.assertIn("unknown block type Ad. Did you mean And?", [p["message"] for p in state["problems"]])
        for text in ("[]", '{"schema": 1, "groups": []}', '{"schema": 3}', "{", '{"schema": 3, "schema": 3, "groups": []}'):
            with self.assertRaises(ValueError):
                bench.open(text)
        self.assertEqual(bench.state()["name"], "Half")


class TrialTest(unittest.TestCase):
    def test_the_plant_and_held_values(self):
        bench, state = example()
        self.assertTrue(state["plant"])
        bench.start(outdoor=-10)
        reply = bench.run(120, watch=["L1Supply", "L1Valve", "Nothing"])
        self.assertEqual((reply["time"], reply["elapsed"], len(reply["samples"]), len(reply["samples"][0])), ("2026-01-14T12:02:00", 120, 60, 3))
        self.assertEqual([row[0] for row in reply["samples"]], [2.0 * i for i in range(1, 61)])
        self.assertGreater(reply["values"]["L1Valve"], 0)
        self.assertEqual(reply["plant"]["broken"], [])
        held = bench.put("L2Supply", 46)
        self.assertEqual(held["held"], {"L2Supply": 46})
        self.assertEqual([a["name"] for a in bench.run(15)["alarms"] if a["active"]], ["L2Tripped"])
        reply = bench.put("L1Supply", fault=True)
        self.assertEqual(reply["held"], {"L2Supply": 46, "L1Supply": None})
        self.assertIn("L1SensorFault", [a["name"] for a in bench.run(15)["alarms"] if a["active"]])
        bench.put("L2Supply", release=True)
        bench.put("L1Supply", release=True)
        reply = bench.run(30)
        self.assertEqual((reply["held"], [a for a in reply["alarms"] if a["active"]]), ({}, []))
        self.assertLess(reply["values"]["L2Supply"], 46)
        bench.put("L2SafetySwitch", True)
        self.assertEqual([a["name"] for a in bench.run(10)["alarms"] if a["active"]], ["L2Tripped"])
        reply = bench.process(outdoor=20, tap=0.2, broken=["LV"], L1=0.5)
        self.assertEqual((reply["plant"]["outdoor"], reply["plant"]["broken"], reply["values"]["L1Pressure"]), (20, ["LV"], 0.5))
        self.assertIn("LVPumpAlarm", [a["name"] for a in bench.run(20)["alarms"] if a["active"]])

    def test_settings_schedules_and_acknowledgement(self):
        bench, _ = example()
        bench.start("2026-01-14T21:59:50")
        self.assertEqual(bench.run(5)["values"]["L1Setpoint"], bench.run(1)["values"]["L1Setpoint"])
        before = bench.run(1)["values"]["L1Setpoint"]
        bench.put("Outdoor", -20)
        bench.put("OutdoorFilter", 0)
        cold = bench.run(2)["values"]["L1Setpoint"]
        self.assertNotEqual(before, cold)
        self.assertEqual(bench.run(5)["values"]["L1Setpoint"], cold - 5)  # the night began at 22:00
        bench.put("L1Night", False)
        self.assertEqual(bench.run(2)["values"]["L1Setpoint"], cold)
        bench.put("L1Night", release=True)
        self.assertEqual(bench.run(2)["values"]["L1Setpoint"], cold - 5)
        bench.put("L1Drop", 2)
        self.assertEqual(bench.run(2)["values"]["L1Setpoint"], cold - 2)
        self.assertEqual(bench.put("L1Drop", release=True)["values"]["L1Drop"], 5)
        reply = bench.run(30)
        alarm = next(a for a in reply["alarms"] if a["active"])
        self.assertFalse(alarm["acknowledged"])
        bench.acknowledge(alarm["name"])
        self.assertTrue(next(a for a in bench.run(1)["alarms"] if a["name"] == alarm["name"])["acknowledged"])
        with self.assertRaisesRegex(ValueError, "is not a sensor"):
            bench.put("L1Drop", fault=True)
        with self.assertRaisesRegex(ValueError, "start the simulation with the plant first"):
            bench.process(outdoor=1)

    def test_a_change_ends_the_trial(self):
        bench, _ = example()
        bench.start()
        bench.edit("set", name="L1P", key="value", value=70)
        for action in (dict(action="run", seconds=1), dict(action="put", name="L1P", value=1), dict(action="acknowledge", name="L1PumpAlarm")):
            with self.assertRaisesRegex(ValueError, "start the simulation first"):
                bench.answer(action)

    def test_the_display(self):
        bench, _ = example()
        number, seen, wait = None, {}, [workbench.base.VIEW + 31]
        while wait:
            number = wait.pop()
            seen[number] = page = bench.screen(number)
            wait += [row["page"] for row in page["rows"] if row["page"] and row["page"] not in seen and row["page"] not in wait]
        self.assertGreater(len(seen), 40)  # every page that can be reached can also be shown
        pages = {page["title"]: {row["label"]: row for row in page["rows"]} for page in seen.values()}
        self.assertEqual((pages["Radiators L1"]["L1 setpoint"]["value"], pages["Radiators L1"]["L1 setpoint"]["edit"]), ("0.0 °C", False))
        self.assertEqual((pages["L1 settings"]["L1 proportional band"]["value"], pages["L1 settings"]["L1 proportional band"]["level"]), ("60 %", 2))
        self.assertNotIn("L1 room setpoint", pages["L1 settings"])
        self.assertEqual(pages["Overview"]["Heating season"]["value"], "Automatic")
        bench.start(outdoor=-10)
        bench.put("L1RoomUse", True)
        bench.run(20)
        room = {row["label"]: row["value"] for row in bench.screen(next(n for n, p in seen.items() if p["title"] == "L1 settings"))["rows"]}
        self.assertEqual(room["L1 room setpoint"], "21.0 °C")
        with self.assertRaisesRegex(ValueError, "there is no menu page"):
            bench.screen(1)

    def test_large_parts_get_a_warning(self):
        bench, state = example()
        self.assertEqual(state["summary"]["warnings"], [])
        state = bench.edit("set", name="L1P", key="text", value="A text that is longer than any display text known so far")
        self.assertEqual(state["summary"]["warnings"], ["display text of a value: 56, at most 38 in the original projects (L1P)"])

    def test_objects_and_registers(self):
        bench, state = example()
        found, rows = bench.objects(), bench.registers()
        self.assertEqual((len(found), len(rows)), (state["summary"]["objects"], state["summary"]["registers"]))
        valve = next(item for item in found if item["point"] == "L1Valve")
        self.assertEqual((valve["kind"], valve["role"], valve["text"], valve["path"]), ("Analog value", "output", "L1 valve", "objects/basicobjects/processobjects"))
        self.assertIn("a block", valve["used"])
        row = next(row for row in rows if row["name"] == "L1Supply")
        self.assertEqual((row["address"], row["count"], row["form"], row["write"]), (1002, 2, "signed 32 bits, high word first, × 10", True))
        self.assertEqual(row["what"], "value")
        self.assertTrue(any(r["name"] == "Controller" and r["role"] == "controller" for r in rows))
        self.assertEqual(rows, sorted(rows, key=lambda row: row["address"]))


class FolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def draft(self, name, **settings):
        bench, _ = example()
        for point, value in settings.items():
            bench.edit("set", name=point, key="value", value=value)
        app.save(bench.application, self.folder / name)
        return self.folder / name

    def steps(self, reply):
        return {step["title"]: step["state"] for step in reply["steps"]}

    def test_a_build_is_read_back_and_checked(self):
        build = self.draft("one")
        steps = self.steps(workbench.validate(build))
        self.assertEqual({key: steps[key] for key in ("Contents", "Recorded checksums", "Display texts", "Physical channels", "Same result again", "Package")},
                         {"Contents": "ok", "Recorded checksums": "ok", "Display texts": "ok", "Physical channels": "ok", "Same result again": "ok", "Package": "info"})
        self.assertEqual(steps["Block libraries"], "error")  # a draft has no library files
        table = build / "Device/objects/Radiators/objects/OBJECT_SOFTPOINT.bin"
        data = bytearray(table.read_bytes())
        data[276] ^= 1  # another constant, which is still valid
        table.write_bytes(data)
        steps = self.steps(workbench.validate(build))
        self.assertEqual((steps["Contents"], steps["Recorded checksums"], steps["Same result again"]), ("ok", "error", "error"))
        table.write_bytes(data[:-1])
        steps = self.steps(reply := workbench.validate(build))
        self.assertEqual((steps["Contents"], reply["ok"]), ("error", False))

    def test_a_folder_is_inspected(self):
        build = self.draft("one")
        reply = workbench.inspect(build / "Device")
        steps = self.steps(reply)
        self.assertEqual((steps["Recorded checksums"], steps["Own settings"], steps["Start counter"]), ("ok", "warning", "info"))
        self.assertEqual((reply["unit"], [group["name"] for group in reply["groups"]]), (1, ["Common", "Radiators", "FloorHeating", "HotWater", "AlarmOutput"]))
        (build / "build.json").unlink()
        (build / "Device/notes.txt").write_text("x")
        steps = self.steps(workbench.inspect(build / "Device"))
        self.assertEqual((steps["Recorded checksums"], steps["Other files"]), ("info", "warning"))
        with self.assertRaises((OSError, ValueError)):
            workbench.inspect(self.folder / "nothing")

    def test_two_folders_are_compared(self):
        one, two = self.draft("one"), self.draft("two", L1P=70, L1Shift=1)
        same = workbench.compare(one / "Device", one / "Device")
        self.assertEqual((same["files"]["changed"], same["objects"]["changed"], same["blocks"]["changed"]), ([], [], []))
        found = workbench.compare(one / "Device", two / "Device")
        self.assertEqual({item["name"]: item["fields"][0] for item in found["objects"]["changed"]}, {"L1P": "value 60 → 70", "L1Shift": "value 0 → 1"})
        self.assertEqual((found["files"]["changed"], found["registers"]["added"]), (["objects/basicobjects/processobjects/OBJECT_ANALOG_VALUE.bin"], 0))
        self.assertNotEqual(*found["fingerprints"])
        bench, _ = example()
        bench.edit("connect", target="L1Control.Min", source="L1Shift")
        bench.edit("add_block", type="And", group="Common", name="Extra")
        bench.edit("connect", target="Extra.Input1", source="L1PumpRuns")
        app.save(bench.application, self.folder / "three")
        blocks = workbench.compare(one / "Device", self.folder / "three/Device")["blocks"]
        self.assertEqual((blocks["added"], blocks["removed"], blocks["same"]), (["Common.Extra · And"], [], 76))
        self.assertIn("Radiators.L1Control.Min", blocks["changed"])

    def test_private_values_are_not_shown(self):
        bench, _ = example()
        objects = bench.application.device.objects
        user = objects[workbench.base.USER]
        self.assertEqual(workbench.display_text(user), "")
        other = workbench.model.TextObject.parse(user.encode())
        for prop in other.properties:
            for _, values in prop.rows:
                values[-1:] = [b"4321"]
        self.assertTrue(all("4321" not in line and "→" not in line for line in workbench.differences(user, other)))

    @unittest.skipUnless(os.environ.get("OUFLEX_FACTORY") and os.environ.get("OUFLEX_DEVICE"), "needs private local files")
    def test_a_build_for_a_controller(self):
        bench, _ = example()
        reply = bench.compile(os.environ["OUFLEX_FACTORY"], str(self.folder / "build"), libraries=os.environ["OUFLEX_DEVICE"],
                              words=os.environ["OUFLEX_DEVICE"], language="fi")
        self.assertEqual({step["state"] for step in reply["steps"]}, {"ok"})
        self.assertIn("all 558 points agree", str(reply["steps"]))
        self.assertTrue(workbench.inspect(os.environ["OUFLEX_FACTORY"])["ok"])
        self.assertEqual(workbench.compare(os.environ["OUFLEX_FACTORY"], reply["path"])["blocks"]["removed"], ["BindingApplication.Binding_0 · libouman_helpers.PointTransferAnalog"])


class ProcessTest(unittest.TestCase):
    def test_one_answer_for_each_line(self):
        requests = [dict(action="catalog"), dict(action="open", text=THREE.read_text(encoding="utf-8")), dict(action="nothing"), dict(action="run", seconds=1),
                    dict(action="start"), dict(action="run", seconds=0.2), dict(action="run", second=1), dict(action="objects")]
        text = "".join(json.dumps(request) + "\n" for request in requests[:3]) + "not JSON\n" + "".join(json.dumps(request) + "\n" for request in requests[3:])
        run = subprocess.run([sys.executable, "-I", "-B", str(SERVICE / "ouflex_workbench.py")], input=text, capture_output=True, text=True, encoding="utf-8", timeout=60)
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertEqual(["error" in reply for reply in replies], [False, False, True, True, True, False, False, True, False])
        self.assertEqual(replies[6]["result"]["elapsed"], 0.2)
        self.assertEqual(len(replies[0]["result"]["blocks"]), 46)

    def test_the_session_has_no_network_functions(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import ouflex_workbench; print('socket' in sys.modules, 'ouflex_loader' in sys.modules)"
        run = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(SERVICE)], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.stdout.split(), ["False", "False"], run.stderr)


if __name__ == "__main__":
    unittest.main()
