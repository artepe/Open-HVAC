"""The compiler of whole applications and the three-circuit example. No vendor files."""
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE))
try:
    import ouflex_app as app
    import ouflex_base as base
    import ouflex_blocks as blocks
    import ouflex_model as model
    import ouflex_objects as objects
    import ouflex_plant as plant
finally:
    sys.path.pop(0)

THREE = SERVICE.parents[2] / "docs/ouman/ouflex/compiler/three-circuits.json"
SMALL = {
    "schema": 3, "name": "Small", "title": "Small test|Pieni koe",
    "sensors": {"Outdoor": {"text": "Outdoor|Ulkona", "value": 0, "unit": "°C", "limits": [-50, 50], "step": 0.1, "channel": "UI 1"},
                "Supply": {"text": "Supply|Menovesi", "value": 30, "unit": "°C", "step": 0.1, "channel": "UI 2", "enabled": False},
                "PumpRuns": {"text": "Pump state|Pumpun tila", "value": False, "channel": "DI 1"}},
    "settings": {"Drop": {"text": "Night drop|Yöpudotus", "value": -5, "unit": "°C", "limits": [-20, 0], "note": "A guess"},
                 "Limit": {"text": "Freezing|Jäätyminen", "value": 15, "unit": "°C", "limits": [0, 30], "preliminary": False}},
    "values": {"Setpoint": {"text": "Setpoint|Asetusarvo", "from": "Sum.Output", "unit": "°C", "step": 0.1}},
    "outputs": {"Valve": {"text": "Valve|Venttiili", "from": "Control.Output", "unit": "%", "channel": "AO 1", "signal": "0-10 V"},
                "Pump": {"text": "Pump|Pumppu", "from": "Season.Output", "channel": "R1"}},
    "schedules": {"Night": {"text": "Night|Yö", "week": [["mon-fri", "22:00", True], ["tue-sat", "06:00", False]]}},
    "alarms": {"Stopped": {"text": "The pump is stopped|Pumppu seisoo", "from": "Differs.Output", "shows": "Supply"}},
    "groups": [{"name": "Heating", "interval": 1000, "blocks": [
        {"name": "Control", "type": "Pid", "inputs": {"SetPoint": "Setpoint", "Measure": "Supply", "Feedback": "~Control.Output"}},
        {"name": "Sum", "type": "Add", "inputs": {"A": "Curve.Output", "B1": "DropNow.Output"}},
        {"name": "DropNow", "type": "SwitchAn", "inputs": {"Select": "Night", "Input0": 0, "Input1": "Drop"}},
        {"name": "Curve", "type": "Compensator", "inputs": {"Input": "Outdoor", "In1": -20, "Out1": 60, "In2": 20, "Out2": 20}},
        {"name": "Season", "type": "LessThan", "inputs": {"A": "Outdoor", "B": 16}},
        {"name": "Differs", "type": "Xor", "inputs": {"Input1": "Pump", "Input2": "PumpRuns"}},
        {"name": "Freeze", "type": "AnalogAlarm", "inputs": {"Input": "Supply", "LowLimit": "Limit", "EntryDelay": 20},
         "alarm": {"text": "Freezing|Jäätymisvaara"}}]}],
    "pages": [{"name": "Circuit", "title": "Circuit|Piiri", "rows": ["Setpoint", "Valve", "Pump", {"page": "Settings"}, "Night", "Freeze"]},
              {"name": "Settings", "title": "Settings|Asetukset", "rows": ["Drop", {"point": "Limit", "hide": ["Drop", "==", 0]}]}]}


def small(*changes):
    """The small design with changes such as (value, "settings", "Drop", "value"). None takes the key away."""
    design = copy.deepcopy(SMALL)
    for value, *path, last in changes:
        place = design
        for key in path:
            place = place[key]
        if value is None:
            del place[last]
        else:
            place[last] = value
    return design


class CompilerTest(unittest.TestCase):
    def test_the_order_follows_the_wires(self):
        application = app.compile_design(SMALL)
        report = application.report()
        self.assertEqual(report["order"], {"Heating": ["DropNow", "Curve", "Sum", "Control", "Season", "Differs", "Freeze"]})
        self.assertEqual(report["links"], {"point": 8, "same round": 4, "previous round": 1})
        self.assertEqual(report["previous"], ["Control.Output → Control.Feedback"])
        self.assertEqual((report["physical_pins"], report["unused"], report["draft"]), (0, [], True))
        self.assertEqual(report["preliminary"], {"Drop": "A guess", "Night": ""})
        self.assertEqual(report["defaults"]["Control.P"], 200)
        self.assertEqual({name: item["enabled"] for name, item in report["channels"].items()},
                         dict.fromkeys(("Outdoor", "Supply", "PumpRuns", "Valve", "Pump"), False))

    def test_every_result_has_one_place(self):
        application = app.compile_design(SMALL)
        written = [(oid, prop) for _, _, way, oid, prop, _ in application.device.pins if way == 1]
        self.assertEqual(len(written), len(set(written)))
        self.assertTrue(all(oid for oid, _ in written))  # every output has an object, as in the original projects
        self.assertEqual(application.names["Setpoint"], application.names["Sum.Output"])

    def test_the_modbus_map(self):
        registers = app.compile_design(small((2500, "settings", "Limit", "register"))).report()["registers"]
        self.assertEqual(registers["Outdoor"], dict(address=1000, count=2, scale=10, write=True))
        self.assertEqual(registers["PumpRuns"], dict(address=1004, count=1, scale=1, write=True))
        self.assertEqual(registers["Setpoint"], dict(address=3000, count=2, scale=10, write=False))
        self.assertEqual([registers[name]["address"] for name in ("Drop", "Limit", "Valve", "Pump", "Night", "Stopped", "Freeze")],
                         [2000, 2500, 4000, 4002, 14000, 5000, 5001])
        with self.assertRaisesRegex(ValueError, "register 2000 is used twice"):
            app.compile_design(small((2000, "settings", "Limit", "register")))

    def test_the_menus(self):
        device = app.compile_design(SMALL, language="fi").device
        rows = {}
        for oid, obj in device.objects.items():
            if oid >> 22 == 29 and obj.one(211).rows:
                rows[obj.scalar(28).decode()] = [(int(t[1]), l[0].decode(), f[0].decode()) for (_, t), (_, l), (_, f) in
                                                 zip(*(obj.one(n).rows for n in (211, 210, 566)))]
        ids = app.compile_design(SMALL).report()["ids"]
        self.assertEqual(rows["Piiri"][0], (ids["Setpoint"], "Asetusarvo", "{PT=2{MC=3{UN=0{DS=1{BV=0{PI=85{"))
        self.assertEqual([label for _, label, _ in rows["Piiri"]], ["Asetusarvo", "Venttiili", "Pumppu", "Asetukset", "Yö", "Jäätymisvaara"])
        self.assertEqual(rows["Asetukset"], [
            (ids["Drop"], "Yöpudotus", "{PT=3{MI=-20{MA=0{UN=0{DS=1{BV=0{PI=85{"),
            (ids["Limit"], "Jäätyminen", f"{{PT=3{{VR={ids['Drop']}|85|0|0{{MI=0{{MA=30{{UN=0{{DS=1{{BV=0{{PI=85{{")])
        self.assertEqual([label for _, label, _ in rows["Yö"]], ["Nyt", "Viikko-ohjelma", "Poikkeuskalenteri", "Erikoispäivät"])
        self.assertEqual([label for _, label, _ in rows["Jäätymisvaara"]], ["Tuloviive", "Jäätyminen"])
        start = device.objects[base.VIEW + 31].one(210).rows
        self.assertEqual([row[0].decode() for _, row in start][:2], ["Piiri", "Järjestelmäasetukset"])

    def test_all_problems_are_found_at_once(self):
        design = small(("Sum.Outptu", "values", "Setpoint", "from"), (30, "settings", "Drop", "value"), (True, "outputs", "Valve", "enabled"),
                       ("PId", "groups", 0, "blocks", 0, "type"))
        with self.assertRaises(app.DesignError) as caught:
            app.Design(design)
        self.assertLessEqual({("Setpoint", "Sum has no output Outptu. It has Output"), ("Drop", "the value 30 is outside -20…0"),
                              ("Valve", "physical channels are not in use yet. Set enabled to false"),
                              ("Control", "unknown block type PId. Did you mean Pid?")}, set(caught.exception.problems))

    def test_each_mistake_is_named(self):
        block, blocks_of = ("groups", 0, "blocks"), SMALL["groups"][0]["blocks"]
        for change, where, message in (
                ((3.5, "schema"), "design", "schema has a value of the wrong type"),
                ((2, "schema"), "design", "expected schema 3"),
                ((1, "sensors", "Outdoor", "vale"), "Outdoor", "unknown key vale. Did you mean value?"),
                ((None, "sensors", "Outdoor", "text"), "Outdoor", "text is missing"),
                (("a;b", "sensors", "Outdoor", "text"), "Outdoor", "a text must be short"),
                (("K", "sensors", "Outdoor", "unit"), "Outdoor", "unknown unit K"),
                (("UI 2", "sensors", "Outdoor", "channel"), "Supply", "the channel UI 2 is planned twice"),
                (("DI 1", "sensors", "Outdoor", "channel"), "Outdoor", "DI 1 cannot measure a number"),
                (("R1", "outputs", "Valve", "channel"), "Valve", "R1 does not fit a number"),
                (("Season.Output", "outputs", "Valve", "from"), "Pump", "Season.Output already goes to Valve"),
                (([["mon", "25:00", True]], "schedules", "Night", "week"), "Night", "is not a change like"),
                (([["mon", "1:00", True]], "schedules", "Night", "week"), "Night", "is not a change like"),
                (([["fri-mon", "01:00", True]], "schedules", "Night", "week"), "Night", "is not a change like"),
                (([["mon", "01:00", True], ["daily", "01:00", False]], "schedules", "Night", "week"), "Night", "two changes on the same day"),
                (("Setpoint", "alarms", "Stopped", "from"), "Stopped", "an alarm needs an on/off value"),
                ((0, "alarms", "Stopped", "priority"), "Stopped", "priority must be 1…5"),
                (("Supplly", "alarms", "Stopped", "shows"), "Stopped", "there is no point Supplly. Did you mean Supply?"),
                ((300, "groups", 0, "interval"), "Heating", "the interval must be one of"),
                (("Supply", *block, 1, "name"), "Supply", "the name Supply is used twice"),
                (("1st", *block, 1, "name"), "1st", "a name begins with a letter"),
                (({"Z": 1}, *block, 1, "inputs"), "Sum.Z", "Add has no input Z"),
                (("Season.Output", *block, 1, "inputs", "A"), "Sum.A", "is on/off, but the input needs a number"),
                (("Nothing", *block, 1, "inputs", "A"), "Sum.A", "there is no Nothing"),
                (("~Outdoor", *block, 1, "inputs", "A"), "Sum.A", "~ means the previous round of a block"),
                ((0.125, *block, 1, "inputs", "A"), "Sum.A", "a constant has at most two decimals"),
                ((True, *block, 1, "inputs", "A"), "Sum.A", "this input needs a number"),
                ((2, *block, 2, "inputs", "Select"), "DropNow.Select", "this input needs true or false"),
                ((0, *block, 0, "inputs", "P"), "Control.P", "this input must stay above zero"),
                (("Limit", *block, 0, "inputs", "P"), "Control.P", "above zero. Set the limits of Limit"),
                (("Control.Output", *block, 0, "inputs", "Feedback"), "Control", "the block uses its own result. Mark that input with ~"),
                (("Control.Output", *block, 3, "inputs", "Input"), "Heating", "a loop: Curve → Sum → Control → Curve. Mark one of these inputs with ~"),
                (({}, *block, 1, "inputs"), "Sum", "nothing is connected to the block"),
                (({"text": "A"}, *block, 1, "alarm"), "Sum", "Add is not an alarm block"),
                ((None, *block, 6, "alarm"), "Freeze", "an alarm block needs an alarm with a text"),
                ((1, *block, 6, "inputs", "EvState"), "Freeze.EvState", "the compiler connects this input"),
                (([], *block), "Heating", "the group has no blocks"),
                (([*blocks_of, 5], *block), "Heating, block 8", "expected an object"),
                (("Settigs", "pages", 0, "rows", 3, "page"), "page Circuit, row 4", "there is no page Settigs. Did you mean Settings?"),
                ((["Drp"], "pages", 1, "rows"), "page Settings, row 1", "there is no point Drp. Did you mean Drop?"),
                (([{"curve": "Curve"}], "pages", 1, "rows"), "page Settings, row 1", "Curve is not a Curve_5p block"),
                (([{"point": "Drop", "hide": ["Drop", "=", 0]}], "pages", 1, "rows"), "page Settings, row 1", "hide is a point"),
                (("Circuit", "pages", 1, "name"), "pages", "two pages have the same name")):
            with self.subTest(message, where=where):
                with self.assertRaises(app.DesignError) as caught:
                    app.Design(small(change))
                self.assertTrue(any(place == where and message in text for place, text in caught.exception.problems), caught.exception.problems)

    def test_a_broken_file_does_not_break_the_check(self):
        for data in (None, [], {}, {"schema": 3}, {"schema": 3, "name": "A", "groups": [None, {"name": 1}, {"name": "B", "interval": 1000, "blocks": [None]}]},
                     {**SMALL, "sensors": {"Outdoor": None}}, {**SMALL, "pages": [None, {"name": "A", "title": "A", "rows": [None, 1]}]},
                     {**SMALL, "settings": {"Drop": {"text": 1, "value": "x", "limits": ["a", None]}}},
                     {**SMALL, "schedules": {"Night": {"text": "N", "week": [None, ["mon"], ["", "", ""]]}}}):
            with self.assertRaises(app.DesignError):
                app.Design(data)

    def test_the_files_are_written_and_read_back(self):
        with tempfile.TemporaryDirectory() as folder:
            draft = app.compile_design(SMALL)
            libraries = {blocks.library_path(b.kind): b"\x7fELF\x01\x01" + b"\0" * 12 + b"\x28\x00" for b in draft.design.blocks.values()}
            draft.files |= libraries
            draft.device = model.Device(draft.files)
            report = app.save(draft, Path(folder) / "build")
            saved = json.loads((Path(folder) / "build/build.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["generated"]["hashes"], report["generated"]["hashes"])
            self.assertEqual(saved["design"], SMALL)
            self.assertTrue((Path(folder) / "build/Device/objects/Heating/alarmobjects").is_dir())

    def test_a_trial_uses_the_names_of_the_design(self):
        trial = app.Trial(app.compile_design(SMALL), datetime(2026, 1, 14, 21, 59))
        trial.write("Outdoor", -10)
        trial.run(30)
        self.assertEqual((trial.read("Setpoint"), trial.read("Pump"), trial.active()), (50, 1, ["Stopped"]))
        trial.write("PumpRuns", True)
        trial.write("Supply", 5)
        trial.run(45)
        self.assertEqual((trial.read("Setpoint"), trial.active()), (45, ["Freeze"]))
        trial.write("Night", False)
        trial.run(1)
        self.assertEqual(trial.read("Setpoint"), 50)
        with self.assertRaisesRegex(ValueError, "is not a sensor"):
            trial.write("Setpoint", 1)
        with self.assertRaisesRegex(ValueError, "there is no Setpint. Did you mean Setpoint"):
            trial.read("Setpint")


class ThreeCircuitTest(unittest.TestCase):
    """The example in closed loop with the simulated heat distribution centre."""

    @classmethod
    def setUpClass(cls):
        cls.design = app.load(THREE)
        cls.application = app.compile_design(cls.design)

    def start(self, outdoor=-10.0, moment=datetime(2026, 1, 14, 12), **settings):
        trial = app.Trial(self.application, moment)
        for name, value in settings.items():
            trial.write(name, value)
        return trial, plant.Plant(trial, outdoor)

    def test_what_it_consists_of(self):
        report = self.application.report()
        self.assertEqual((report["blocks"], report["physical_pins"], report["unused"], report["approximate"]), (76, 0, [], []))
        self.assertEqual({name: data["channel"] for name, data in report["channels"].items() if data["channel"].startswith("AO")},
                         {"L1Valve": "AO 1", "L2Valve": "AO 2", "LVValve": "AO 3"})
        self.assertEqual(report["previous"], [f"{name}Motor.Output → {name}Control.Feedback" for name in ("L1", "L2", "LV")])
        # Every setting is marked as preliminary and tells why it has its value.
        self.assertEqual(report["preliminary"].keys(), self.design["settings"].keys() | self.design["schedules"].keys())
        self.assertTrue(all(report["preliminary"].values()))

    def test_winter(self):
        trial, process = self.start()
        opened = []
        process.run(20, lambda p: opened.append(p.trial.read("L1Valve")))
        self.assertEqual(set(opened[:14]), {0})  # the valves stay closed until the measurements are there
        self.assertLess(max(opened), 15)
        process.tap = 0.2
        process.run(880)
        for circuit, setpoint in (("L1", 50), ("L2", 33)):
            self.assertAlmostEqual(trial.read(f"{circuit}Setpoint"), setpoint, places=3)
            self.assertAlmostEqual(trial.read(f"{circuit}Supply"), setpoint, delta=1)
        self.assertAlmostEqual(trial.read("LVSupply"), 58, delta=1)
        self.assertEqual((trial.active(), trial.read("CommonAlarm")), ([], 0))
        self.assertTrue(all(trial.read(f"{circuit}Pump") for circuit in ("L1", "L2", "LV")))

    def test_night_drop_and_shift(self):
        trial, process = self.start(moment=datetime(2026, 1, 14, 21, 59))
        process.run(50)
        self.assertEqual(trial.read("L1Setpoint"), 50)
        process.run(20)
        self.assertEqual((trial.read("L1Setpoint"), trial.read("L2Setpoint")), (45, 33))
        trial.write("L1Shift", 2)
        trial.write("L2Shift", 20)
        process.run(2)
        self.assertEqual((trial.read("L1Setpoint"), trial.read("L2Setpoint")), (47, 42))  # the floor has its maximum

    def test_room_compensation(self):
        trial, process = self.start(L1RoomUse=True)
        process.buildings["L1"].room = 19
        process.run(3)
        self.assertAlmostEqual(trial.read("L1Setpoint"), 56, delta=0.1)
        process.faults["L1Room"] = None  # a broken room sensor must not change the heating
        process.run(3)
        self.assertEqual(trial.read("L1Setpoint"), 50)

    def test_summer_and_exercise(self):
        trial, process = self.start(25, datetime(2026, 7, 13, 11, 58))  # a Monday
        process.run(100)
        self.assertEqual([trial.read(name) for name in ("HeatingOn", "L1Valve", "L2Valve", "L1Pump", "L2Pump", "LVPump")], [0, 0, 0, 0, 0, 1])
        process.run(60)
        self.assertEqual((trial.read("L1Pump"), trial.read("L2Pump"), trial.read("L1Valve")), (1, 1, 0))
        process.run(400)
        self.assertEqual((trial.read("L1Pump"), trial.read("L2Pump"), trial.active()), (0, 0, []))

    def test_the_season_can_be_chosen(self):
        trial, process = self.start(25, SeasonMode=1)
        process.run(120)
        self.assertTrue(trial.read("HeatingOn") and trial.read("L1Pump"))
        self.assertEqual(trial.read("L1Setpoint"), 18)  # the lowest supply temperature
        trial.write("SeasonMode", 2)
        process.run(120)
        self.assertEqual((trial.read("HeatingOn"), trial.read("L1Valve"), trial.read("L1Pump")), (0, 0, 1))
        process.run(200)
        self.assertEqual(trial.read("L1Pump"), 0)

    def test_hot_water_follows_the_use(self):
        trial, process = self.start(L1Min=5)
        process.run(300)
        seen = []
        for use, seconds in ((0.1, 120), (0.3, 120), (0.6, 120), (0.15, 150), (0, 150)):
            process.tap = use
            process.run(seconds, lambda p: seen.append(p.exchangers["LV"].sensor))
            self.assertAlmostEqual(seen[-1], 58, delta=2)
        self.assertGreater(min(seen), 45)
        self.assertLess(max(seen), 70)
        self.assertEqual(trial.active(), [])

    def test_pump_fault(self):
        trial, process = self.start()
        process.run(30)
        process.exchangers["L1"].pump_broken = True
        process.run(5)
        self.assertEqual(trial.active(), [])
        process.run(10)
        self.assertEqual((trial.active(), trial.read("CommonAlarm")), (["L1PumpAlarm"], 1))
        process.exchangers["L1"].pump_broken = False
        process.run(10)
        self.assertEqual((trial.active(), trial.read("CommonAlarm")), ([], 0))

    def test_sensor_faults(self):
        trial, process = self.start()
        process.run(200)
        before = {name: trial.read(name) for name in ("L1Valve", "L2Valve", "LVValve")}
        process.faults |= {"L1Supply": None, "LVSupply": None, "Outdoor": None}
        process.run(30)
        self.assertEqual(set(trial.active()), {"L1SensorFault", "LVSensorFault", "OutdoorFault"})
        self.assertAlmostEqual(trial.read("L1Valve"), before["L1Valve"], delta=2)  # heating goes on as it was
        self.assertEqual(trial.read("LVValve"), 0)  # hot water could scald, so its valve closes
        self.assertNotEqual(trial.read("L2Valve"), before["L2Valve"])
        self.assertEqual(trial.read("OutdoorChoice.Output"), -5)
        trial.write("SeasonMode", 2)
        process.run(70)
        self.assertEqual(trial.read("L1Valve"), 0)  # the kept valve still closes when the season ends
        process.faults.clear()
        process.run(20)
        self.assertEqual(trial.active(), [])

    def test_overheating_closes_the_valves(self):
        trial, process = self.start()
        process.run(200)
        self.assertGreater(trial.read("L2Valve"), 5)
        process.faults |= {"L2Supply": 46.0, "LVSupply": 76.0}
        process.run(3)
        self.assertEqual(trial.active(), ["L2Tripped", "LVTripped"])
        self.assertEqual((trial.read("L2Pump"), trial.read("CommonAlarm")), (0, 1))
        process.run(60)
        self.assertEqual((trial.read("L2Valve"), trial.read("LVValve")), (0, 0))
        process.faults |= {"L2Supply": 41.0, "LVSupply": 71.0}  # still inside the hysteresis
        process.run(20)
        self.assertEqual(trial.read("L2Pump"), 0)
        process.faults = {"L2SafetySwitch": True}
        trial.write("L2SafetySwitch", True)
        process.run(20)
        self.assertEqual((trial.active(), trial.read("L2Valve")), (["L2Tripped"], 0))
        trial.write("L2SafetySwitch", False)
        process.run(20)
        self.assertEqual((trial.active(), trial.read("L2Pump")), ([], 1))

    def test_pressure_and_frost(self):
        trial, process = self.start()
        process.pressure["L1"] = 0.5
        process.faults["L2Supply"] = 5.0
        process.run(55)
        self.assertEqual(trial.active(), [])
        process.run(20)
        self.assertEqual(trial.active(), ["L1PressureAlarm"])
        process.run(250)
        self.assertEqual(trial.active(), ["L2FrostAlarm", "L1PressureAlarm"][::-1])
        self.assertEqual(trial.simulation.read(trial.names["L2FrostAlarm"][0], 538), 1)

    def test_district_heat_stops(self):
        trial, process = self.start()
        process.run(400)
        for name in ("L1DeviationAlarm", "LVLowAlarm"):  # shorter delays than in the design to keep the test short
            trial.simulation.write(trial.names[f"{name}.EntryDelay"][0], 60.0)
        process.primary = 25.0
        process.run(500)
        self.assertEqual(trial.active(), ["L1DeviationAlarm", "LVLowAlarm"])
        self.assertEqual(trial.read("LVValve"), 100)
        acknowledged = trial.simulation.read(trial.names["LVLowAlarm"][0], 0)
        trial.acknowledge("LVLowAlarm")
        process.run(2)
        self.assertEqual((acknowledged & 0x80, trial.simulation.read(trial.names["LVLowAlarm"][0], 0) & 0x80), (0, 0x80))
        self.assertIn("LVLowAlarm", trial.active())

    @unittest.skipUnless(os.environ.get("OUFLEX_FIRMWARE") and os.environ.get("OUFLEX_DEVICE"), "needs private local files")
    def test_own_libraries_and_object_code(self):
        files = model.read_files(os.environ["OUFLEX_DEVICE"])[0]
        application = app.compile_design(self.design, language="fi", own=base.kept_objects(files), libraries=files)
        self.assertFalse(application.package.draft)
        # Every object is in a folder where the original project keeps objects of its class.
        original = model.Device(files, libraries=False)
        places = [{(obj.oid >> 22, "group" if path.split("/")[1] in groups else path.split("/")[1], *path.split("/")[2:-1])
                   for path, found in device.tables.items() for obj in found}
                  for device in (original, application.device) for groups in [{app.get("name") for app in device.root[1:]}]]
        self.assertLessEqual(places[1], places[0])
        code = objects.ObjectCode(os.environ["OUFLEX_FIRMWARE"], odd="correct")
        _, other = code.check_device(application.device)
        # Only the schedule works out its present value when it is loaded.
        self.assertEqual({application.device.objects[oid].name for oid in other}, {b"L1Night"})
        pair = [plant.Plant(app.Trial(application, models=models)) for models in (True, False)]
        for minute in range(3):
            for process in pair:
                process.tap = 0.2 * minute
                process.run(60)
            ours, theirs = (process.trial.simulation.values for process in pair)
            self.assertEqual({key: (value, theirs[key]) for key, value in ours.items() if value != theirs[key]}, {}, minute)


class PlantTest(unittest.TestCase):
    def test_the_exchanger_keeps_the_energy(self):
        numbers = [(0.3, 110, 1.2, 40, 5), (0.02, 80, 1.6, 30, 3), (0.8, 75, 0.05, 10, 11), (0.5, 90, 0.5, 20, 4)]
        for primary, hot, secondary, cold, conductance in numbers:
            heat = plant.exchanged(primary, hot, secondary, cold, conductance)
            self.assertGreater(hot - heat / primary / plant.CP, cold)  # neither side can cross the other's inlet
            self.assertLessEqual(cold + heat / secondary / plant.CP, hot)
            self.assertGreaterEqual(plant.exchanged(primary, hot, secondary, cold, conductance * 2), heat)
        self.assertEqual(plant.exchanged(0, 110, 1, 40, 5), 0)
        self.assertEqual((plant.flow_share(0), plant.flow_share(100)), (0, 1))


class CommandTest(unittest.TestCase):
    def test_the_example_is_one_line_for_each_part(self):
        text = THREE.read_text(encoding="utf-8")
        self.assertLess(max(map(len, text.splitlines())), 700)
        self.assertFalse(re.search(r'"enabled": true', text))


if __name__ == "__main__":
    unittest.main()
