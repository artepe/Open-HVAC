"""Exercise the actual release files without needing Home Assistant or hardware."""
from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from tools.ouflex_simulator import Model
from tools.release.build_releases import build, tracked
from tools.release.check_ha import frame
from test_c203_usb import FakePort, VALUES
from test_c_series_writes import OUNET
from test_ouflex_lab import WireSocket
from test_s203_usb import FakePort as S203Port


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("open-hvac")
    archive = build("home-assistant", tmp, tracked())
    with ZipFile(archive) as z:
        assert z.testzip() is None
        z.extractall(tmp)
    root = tmp / archive.stem
    with patch.object(sys, "path", [str(root / "custom_components"),
                                    str(root / "tools/service_pro/nibe"), *sys.path]):
        # The offline driver tests do not install Home Assistant. Only the package
        # initializer requires its configuration helper. CI also boots the real integration.
        validation = Mock()
        with pytest.MonkeyPatch.context() as stub:
            stub.setitem(sys.modules, "homeassistant.helpers", SimpleNamespace(config_validation=validation))
            importlib.import_module("open_hvac")
        validation.config_entry_only_config_schema.assert_called_once_with("open_hvac")
        yield SimpleNamespace(
            root=root,
            diagnostics=importlib.import_module("open_hvac.diagnostics"),
            ouman=importlib.import_module("open_hvac.ouman"),
            profiles=importlib.import_module("open_hvac.profiles"),
            nibe=importlib.import_module("open_hvac.nibe"),
            relay=importlib.import_module("ha_relay"),
        )


def test_discovery_manifest_and_localized_setup(bundle):
    component = bundle.root / "custom_components/open_hvac"
    matches = json.loads((component / "manifest.json").read_text())["usb"]
    assert {(m["vid"], m["pid"]) for m in matches} == {("EB03", "0920"), ("2764", "1770")}
    assert all(m.get("manufacturer") or m.get("description") for m in matches)

    def fields(item):
        if isinstance(item, str):
            return sorted(re.findall(r"{\w+}", item))
        return {key: fields(value) for key, value in item.items()}

    en = json.loads((component / "strings.json").read_text())
    fi = json.loads((component / "translations/fi.json").read_text())
    assert fields(fi) == fields(en)
    assert "seuranta" in fi["config"]["step"]["usb_confirm"]["description"]


def test_usb_port_ownership_and_stale_device(bundle):
    usb = bundle.ouman.usb_identity
    port = "/dev/ttyACM3"
    alias = "/dev/serial/by-path/physical-connector"
    with patch.object(usb, "realpath", side_effect=lambda p: port if p == alias else p):
        assert usb.available_port(alias, []) == port
        assert usb.available_port(port, [alias]) is None
        with pytest.raises(usb.UnsupportedUSB):
            usb.available_port("socket://example.invalid:9876", [])
    info = SimpleNamespace(vid="EB03", pid="0920", manufacturer="OUMAN", description="Ouman EH-800")
    other = SimpleNamespace(vid=0xEB03, pid=0x1111, device=port)
    with patch.object(usb.list_ports, "comports", return_value=[other]), \
            patch.object(usb.OumanUSB, "_command") as command, patch.object(usb.c203_usb, "Session") as session:
        with pytest.raises(OSError):
            usb.identify(port, info)
        info.manufacturer = "Unexpected"
        with pytest.raises(usb.UnsupportedUSB):
            usb.identify(port, info)
        info.vid, info.pid = "0001", "0002"
        with pytest.raises(usb.UnsupportedUSB):
            usb.identify(port, info)
        session.assert_not_called()
        command.assert_not_called()


@pytest.mark.parametrize("model", ["EH-800", "EH-800B"])
def test_usb_eh800_unit_identity_and_swapped_controller(bundle, model):
    driver = bundle.ouman
    usb = driver.usb_identity
    device = "/dev/ttyACM0"
    port = SimpleNamespace(vid=0xEB03, pid=0x0920, device=device)
    info = SimpleNamespace(vid="EB03", pid="0920", manufacturer="Ouman Oy")
    controller = f"Device: OUMAN {model}  V3.1.3 \r\nSerial Number: 12345678\r\n"
    actuator = "Actuator: example\r\nSerial Number: 23456789\r\nKohde: private-site\r\n"
    with patch.object(usb.list_ports, "comports", return_value=[port]), \
            patch.object(usb.OumanUSB, "_command", return_value=controller + actuator) as command, \
            patch.object(usb.OumanUSB, "property") as change, patch.object(usb.OumanUSB, "get_property") as read:
        data = usb.identify(device, info)
        assert data["profile"] == "eh800" and data["model"] == model and data["firmware"] == "3.1.3"
        assert all(value not in str(data) for value in ("private-site", "12345678", "23456789"))
        command.return_value = controller + actuator.replace("23456789", "34567890")
        assert usb.identify(device, info) == data
        command.return_value = controller.replace("12345678", "13345678") + actuator
        with pytest.raises(usb.UnsupportedUSB):
            driver.poll(data)
        with pytest.raises(usb.UnsupportedUSB):
            driver.reading(data, "setting_56")
        with pytest.raises(usb.UnsupportedUSB):
            driver.write({**data, "allow_writes": True}, "setting_56", 21, 20)
        read.assert_not_called()
        change.assert_not_called()
        for bad in (controller.replace(model, "EH-203"), controller.replace("12345678", "00000000"),
                    controller.split("Serial")[0], controller + "Serial Number: 45678901\n", ""):
            command.return_value = bad + actuator
            with pytest.raises(usb.UnsupportedUSB):
                usb.identify(device, info)
        assert all(call.args == ("DEVINFO",) for call in command.call_args_list)


def test_discovery_s203_over_shared_com5_reads_two_properties(bundle):
    usb = bundle.ouman.usb_identity
    port = S203Port({})
    port.open, port.close = Mock(), Mock()
    path = "/dev/serial/by-path/connector-1"
    device = SimpleNamespace(vid=0x2764, pid=0x1770, device="/dev/ttyACM0",
                             product="OUMAN USB Device", manufacturer="OUMAN")
    info = SimpleNamespace(vid="2764", pid="1770", description=device.product)
    with patch.object(usb.list_ports, "comports", return_value=[device]), \
            patch.object(usb.c203_usb.serial, "Serial", return_value=port), \
            patch.object(usb, "glob", return_value=[path]), patch.object(usb, "realpath", return_value=device.device):
        data = usb.identify(device.device, info)
    assert data == dict(profile="s203_usb", device=path, model="S203 16M", firmware="3.0.10")
    assert port.sent == [b"GETVALUE 1 28\r", b"GETVALUE 1 12\r"]
    port.close.assert_called_once()


def test_diagnostics_do_not_export_identifiers_or_error_text(bundle):
    points = {
        "private-key": bundle.profiles.Point("private-key", "private-site", None,
                                             attributes={"error": "private-host timed out"}),
        "private-path": bundle.profiles.Point("private-path", "private-name", None),
    }
    entry = SimpleNamespace(
        data={"profile": "ouflex_a", "firmware": "private-serial", "host": "private-host"},
        runtime_data=SimpleNamespace(data=points, last_update_success=False,
                                     connection={"allow_writes": False, "map_json": "private-map"}))
    result = asyncio.run(bundle.diagnostics.async_get_config_entry_diagnostics(None, entry))
    assert "private" not in json.dumps(result)
    assert result["missing"] == {"read_error": 1, "no_value": 1}
    assert result["points"] == 2 and result["changes_allowed"] is False


def test_package(bundle):
    component = bundle.root / "custom_components/open_hvac"
    assert len(bundle.profiles.PROFILES) == 18
    assert json.loads((component / "manifest.json").read_text())["domain"] == "open_hvac"
    assert (component / "translations/en.json").read_bytes() == (component / "strings.json").read_bytes()
    guides = list((bundle.root / "guides").glob("*.pdf"))
    assert len(guides) == 20 and all(g.read_bytes().startswith(b"%PDF-") for g in guides)
    assert (bundle.root / "guides/lampoassa-203gt.pdf").is_file()
    assert (component / "drivers/registers.json").is_file()
    assert not list(bundle.root.rglob("*.bin"))


@pytest.mark.parametrize(("model", "firmware", "offset", "count"), [
    ("EH-201/V", "1.28", 172, 1),
    ("EH-201/L", "1.44", 143, 1),
    ("EH-203", "2.18c", 148, 21),
    ("A203", "2.0.2", 817, 8),
    ("C203", "3.0.10", 584, 8),
    ("S203", "3.0.10", 792, 8),
])
def test_model_specific_addresses_and_opt_in(bundle, model, firmware, offset, count):
    driver = bundle.ouman
    data = dict(profile=model, host="controller", port=502, unit_id=1, firmware=firmware)
    bus = Mock()
    bus.identify.return_value = {"objects": {
        "0": "OUMAN", "1": model[3:].replace("/", ""), "2": firmware.replace(".", "")}}
    bus.read.side_effect = lambda addr, n, fc: [{400: 0, 200: 65506, 231: 65236}.get(addr, 210)]
    with patch.object(driver, "tcp_client", return_value=bus):
        points = driver.poll(data)
        assert len(points) == count
        bus.read.assert_any_call(offset, 1, 3)
        if "outdoor" in points:
            assert points["outdoor"].value == -3
        assert not any(p.setting for p in points.values())
        with pytest.raises(ValueError):
            driver.write(data, "l1_room_target", 22, 21)
        with pytest.raises(ValueError):
            driver.poll(dict(data, firmware="0.0"))
        data["allow_writes"] = True
        setting = next(p for p in driver.poll(data).values() if p.setting)
        if model.startswith("EH-"):
            bus.identify.return_value = {"objects": {"0": "OUMAN", "1": "Other", "2": "144"}}
            with pytest.raises(ValueError, match="model mismatch"):
                driver.poll(data)
        with pytest.raises(ValueError):
            driver.write(data, setting.key, 21.5, 22)
        bus.write.assert_not_called()


def test_ouflex_and_sync_guard(bundle):
    driver = bundle.ouman
    data = {"profile": "ouflex", "map_json": json.dumps({
        "schema_version": 1,
        "identity": {"application": "Test", "firmware": "1.1", "model": "Ouflex"},
        "points": [{"key": "alarm", "name": "Alarm", "address_base": 1, "address": 5,
                    "kind": "u16", "entity": "alarm"}]})}
    with patch.object(driver, "tcp_client") as build_client:
        bus = build_client.return_value
        bus.read.return_value = [3]
        assert driver.poll(data)["alarm"].value is True
        bus.read.assert_called_once_with(4, 1, 3)
        with pytest.raises(OSError, match="synchronizing"):
            driver.poll({"profile": "EH-203", "firmware": "2.18c"})
        with pytest.raises(ValueError):
            driver.poll({"profile": "ouflex", "map_json": "[]"})


def test_ouflex_uses_documented_active_mask(bundle):
    driver = bundle.ouman
    masks = {"active": 4, "unacknowledged": 2, "priority": 24, "group": 224}
    doc = {"schema_version": 1, "identity": {"application": "Test", "firmware": "1", "model": "Ouflex"},
           "points": [{"key": "alarm", "name": "Alarm", "address_base": 1, "address": 5,
                       "kind": "u16", "entity": "alarm", "metadata": {"alarm_masks": masks}}]}
    with patch.object(driver, "tcp_client") as build_client:
        for word, active in ((4, True), (1, False), (6, True)):
            build_client.return_value.read.return_value = [word]
            assert driver.poll({"profile": "ouflex", "map_json": json.dumps(doc)})["alarm"].value is active
        masks["active"] = 0
        with pytest.raises(ValueError, match="alarm masks"):
            bundle.profiles.ouflex_map(json.dumps(doc))


def ouflex_point(address, name, entity, **more):
    return dict(key=name.lower(), name=name, address_base=0, address=address, kind="u16",
                entity=entity, source="simulator", **more)


@pytest.fixture
def ouflex(bundle, tmp_path):
    """An Ouflex behind real Modbus frames, with one control of each kind."""
    writable = dict(access="RW", minimum=0, maximum=50)
    data = {"profile": "ouflex", "host": "controller", "port": 502, "unit_id": 1, "allow_writes": True,
            "journal": str(tmp_path / "journal.jsonl"), "map_json": json.dumps({
                "schema_version": 1, "identity": {"application": "Test", "firmware": "1", "model": "Ouflex"},
                "points": [
                    ouflex_point(0, "Setpoint", "number", unit="°C", **writable),
                    ouflex_point(3, "Mode", "select", enums={"0": "Off", "1": "Auto"}, **writable),
                    ouflex_point(3, "Pump", "switch", access="RW", minimum=0, maximum=1),
                    ouflex_point(9, "Absent", "sensor"),
                    ouflex_point(0, "Hand", "number", manual_reg=3, **writable),
                    ouflex_point(4, "Alarm", "alarm")]})}
    model = Model()
    with patch("socket.create_connection", side_effect=lambda *a, **k: WireSocket(model)) as connect:
        yield SimpleNamespace(data=data, model=model, connect=connect, driver=bundle.ouman,
                              journal=tmp_path / "journal.jsonl")


def writes(model):
    return [pdu for pdu in model.requests if pdu[0] in (5, 6, 15, 16)]


def test_ouflex_controls_need_permission_and_a_documented_map(ouflex):
    points = ouflex.driver.poll(ouflex.data)
    assert {key: p.setting and p.setting.control for key, p in points.items()} == {
        "setpoint": "number", "mode": "select", "pump": "switch",
        "absent": None, "hand": None, "alarm": None}
    assert points["mode"].setting.choices == {"0": "Off", "1": "Auto"}
    assert points["setpoint"].setting.step == 1 and points["setpoint"].value == 7
    monitoring = ouflex.driver.poll({**ouflex.data, "allow_writes": False})
    assert not any(p.setting for p in monitoring.values())
    assert monitoring["pump"].binary and monitoring["pump"].value is False
    for data, key in (({**ouflex.data, "allow_writes": False}, "setpoint"), (ouflex.data, "hand"),
                      (ouflex.data, "alarm")):
        with pytest.raises(ValueError):
            ouflex.driver.write(data, key, 9, 7)
    assert not writes(ouflex.model) and not ouflex.journal.exists()


def test_ouflex_write_is_logged_first_sent_once_and_read_back(ouflex):
    assert ouflex.driver.write(ouflex.data, "setpoint", 9, 7) == 9
    assert ouflex.model.holding[0] == 9 and len(writes(ouflex.model)) == 1
    phases = [event.get("phase") for event in map(json.loads, ouflex.journal.read_text().splitlines())]
    assert [p for p in phases if p] == ["original", "write", "write_confirmed"]
    with pytest.raises(ValueError, match="changed since"):
        ouflex.driver.write(ouflex.data, "setpoint", 10, 7)
    with pytest.raises(ValueError, match="bounds"):
        ouflex.driver.write(ouflex.data, "setpoint", 51, 9)
    with pytest.raises(OSError):  # Nothing is sent when it cannot be logged.
        ouflex.driver.write({**ouflex.data, "journal": str(ouflex.journal / "missing")}, "setpoint", 10, 9)
    assert ouflex.model.holding[0] == 9 and len(writes(ouflex.model)) == 1
    ouflex.model.drop_after_write = True
    with pytest.raises((OSError, ouflex.driver.modbus.ModbusError)):
        ouflex.driver.write(ouflex.data, "setpoint", 11, 9)
    assert len(writes(ouflex.model)) == 2  # A lost reply is not a reason to write again.


def test_ouflex_missing_point_and_silent_controller(ouflex):
    points = ouflex.driver.poll(ouflex.data)
    assert points["absent"].value is None and points["absent"].attributes == {"error": ouflex.driver.NO_REGISTER}
    assert points["alarm"].value is True and points["alarm"].attributes["unacknowledged"] is True
    selected = ouflex.driver.poll({**ouflex.data, "selected_points": ["mode", "alarm"]})
    assert set(selected) == {"mode", "alarm"}
    ouflex.connect.reset_mock()
    ouflex.connect.side_effect = TimeoutError("timed out")
    with pytest.raises(OSError, match="No usable"):
        ouflex.driver.poll(ouflex.data)
    assert ouflex.connect.call_count == ouflex.driver.MAX_SILENT
    for code, asked in ((11, ouflex.driver.MAX_SILENT), (4, 6)):  # 6 points in the map
        error = ouflex.driver.modbus.ModbusError(f"Modbus exception {code}", code)
        with patch.object(ouflex.driver.modbus.Client, "read", side_effect=error) as read:
            with pytest.raises(OSError, match="No usable"):
                ouflex.driver.poll(ouflex.data)
        assert read.call_count == asked


def test_ouflex_map_of_another_application(ouflex):
    """At least five registers and a quarter of the map are gone: stop, do not show or write the rest."""
    document = json.loads(ouflex.data["map_json"])

    def poll(gone, real=0):  # One of the 6 points in the document is gone already.
        extra = [ouflex_point(100 + i, f"Gone{i}", "sensor") for i in range(gone)]
        extra += [ouflex_point(1, f"Real{i}", "sensor") for i in range(real)]
        return ouflex.driver.poll({**ouflex.data, "map_json": json.dumps(
            {**document, "points": document["points"] + extra})})

    assert poll(gone=3)["setpoint"].value == 7
    assert poll(gone=4, real=10)["setpoint"].value == 7
    with pytest.raises(ouflex.driver.MapMismatch, match="5 of 10 registers do not exist"):
        poll(gone=4)


def test_ouflex_panel_check_and_pasted_description(bundle, ouflex):
    monitoring = {**ouflex.data, "allow_writes": False}
    assert bundle.ouman.comparable(monitoring) == {"setpoint": "Setpoint (0)"}
    assert bundle.ouman.reading(monitoring, "setpoint") == 7
    assert bundle.ouman.comparable({**monitoring, "selected_points": ["alarm", "hand"]}) is None
    doc, points = bundle.profiles.ouflex_map(bundle.profiles.pasted_map("\ufeff " + OUNET))
    assert doc["identity"]["firmware"] == "unknown" and points
    for text in ("<html/>", "{}", "[]", ""):
        with pytest.raises(ValueError):
            bundle.profiles.pasted_map(text)


@pytest.mark.parametrize("key, legend", [("pump", "Pump (3) · 0 = Off, 1 = On"),
                                        ("mode", "Mode (3) · 0 = Off, 1 = Auto")])
def test_ouflex_panel_check_without_numbers(ouflex, key, legend):
    data = {**ouflex.data, "allow_writes": False, "selected_points": [key, "alarm"]}
    assert ouflex.driver.comparable(data) == {key: legend}
    for value in (0, 1):
        ouflex.model.holding[3] = value
        assert ouflex.driver.reading(data, key) == value
    ouflex.model.holding[3] = 2  # Neither a switch state nor a documented mode.
    with pytest.raises(ValueError):
        ouflex.driver.reading(data, key)
    with pytest.raises(ValueError):
        ouflex.driver.reading(data, "alarm")
    assert not writes(ouflex.model) and not ouflex.journal.exists()


class EH800:
    """Answers GET PROPERTY and SET PROPERTY as the service port does."""

    def __init__(self, settings):
        self.limits = {number: (low, high) for number, _, low, high, _, _ in settings}
        self.values = {number: max(low, 20) for number, (low, _) in self.limits.items()}
        self.sent, self.silent = [], False

    def __call__(self, command, wait=0, retries=3):
        self.sent.append(command)
        action, _, number, *value = command.split()
        number = int(number)
        if value:
            self.values[number] = int(value[0])
        low, high = (v & 0xFFFF for v in self.limits[number])
        return "" if self.silent else f"PROPERTY({number}):'NAME'({low}-{high}) = {self.values[number] & 0xFFFF}\r\n"


@pytest.fixture
def eh800(bundle):
    controller = EH800(bundle.ouman.EH800_SETTINGS)
    with patch.object(bundle.ouman.OumanUSB, "_command", side_effect=controller), \
            patch.object(sys.modules[bundle.ouman.OumanUSB.__module__].time, "sleep"):
        yield SimpleNamespace(controller=controller, driver=bundle.ouman,
                              data={"profile": "eh800", "device": "/dev/fake", "allow_writes": True})


def test_eh800_settings_are_the_same_as_in_the_separate_integration(eh800):
    points = {p.key: p for p in eh800.driver.eh800_settings(eh800.data)}
    assert len(points) == 15 and all(p.setting.control == "number" for p in points.values())
    supply, valve = points["setting_54"], points["setting_92"]
    assert (supply.name, supply.value, supply.unit) == ("L1 Supply minimum", 5, "°C")
    assert (supply.setting.minimum, supply.setting.maximum, supply.setting.step) == (5, 95, 1)
    assert (valve.value, valve.unit, valve.setting.maximum) == (20, None, 100)
    assert points["setting_134"].setting.minimum == -4
    monitoring = {**eh800.data, "allow_writes": False}
    assert not any(p.setting for p in eh800.driver.eh800_settings(monitoring))
    assert eh800.driver.comparable(monitoring)["setting_54"] == "L1 Supply minimum"
    assert eh800.driver.reading(monitoring, "setting_54") == 5
    eh800.controller.sent.clear()
    assert all(p.value is None for p in eh800.driver.eh800_settings(eh800.data, read=False))
    assert not eh800.controller.sent


def test_eh800_write_and_refusals(eh800):
    write = eh800.driver.write
    assert write(eh800.data, "setting_54", 6, 5) == 6
    assert write(eh800.data, "setting_134", -0.3, 2) == -0.3
    sets = [c for c in eh800.controller.sent if c.startswith("SET")]
    assert sets == ["SET PROPERTY 54 60", f"SET PROPERTY 134 {0x10000 - 3}"]
    for data, key, value, expected in (
            ({**eh800.data, "allow_writes": False}, "setting_54", 7, 6),
            (eh800.data, "setting_54", 7, 5), (eh800.data, "setting_54", 96, 6),
            (eh800.data, "setting_54", 6.55, 6), (eh800.data, "setting_84", 7, 6),
            (eh800.data, "measurement_1", 7, 6)):
        with pytest.raises(ValueError):
            write(data, key, value, expected)
    assert [c for c in eh800.controller.sent if c.startswith("SET")] == sets


def test_eh800_stops_asking_a_silent_controller(eh800):
    eh800.controller.silent = True
    assert all(p.value is None for p in eh800.driver.eh800_settings(eh800.data))
    assert len({c.split()[2] for c in eh800.controller.sent}) == eh800.driver.MAX_SILENT


def test_native_fault_and_bits(bundle):
    driver = bundle.ouman
    fixture = Path(__file__).parent / "fixtures/ouman_eh201v/frames.json"
    frames = {r["id"]: bytes.fromhex(r["rx"])[5:-1] for r in
              json.loads(fixture.read_text())["frames"] if r["status_byte"] == 6}
    with patch.object(driver.SerialClient, "read", side_effect=frames.__getitem__):
        points = driver.poll({"profile": "eh201v", "device": "/dev/fake"})
    assert points["dhw_supply_fault"].value is True
    assert points["dhw_supply"].value is None
    assert points["digital_input_1"].value is True
    assert points["dhw_valve_position"].value == 30


def test_eh800_reject_partial_list(bundle):
    driver = bundle.ouman
    data = {"profile": "eh800", "device": "/dev/fake"}
    with patch.object(driver.OumanUSB, "measurements") as read:
        read.return_value = [(2, "C")] * 27
        with pytest.raises(OSError):
            driver.poll(data)
        read.return_value.append((0, "dig"))
        points = driver.poll(data)
        assert points["measurement_10"].unit == "°C"
        assert points["measurement_28"].value is False


@pytest.mark.parametrize("profile", ["s203_usb", "c203_usb"])
def test_console_points_and_inactive_circuit(bundle, profile):
    driver = bundle.ouman
    usb = driver.c203_usb
    if profile == "c203_usb":
        values = {(c, 85): ("29#0#0#" if key == "h2" else "8#0#1.000#")
                  for key, _, c, *_ in driver.CONSOLE}
        port = FakePort({**VALUES, **values})
    else:
        port = S203Port({(s, 85): 0 if key == "h2" else 1 for key, _, _, s, *_ in driver.CONSOLE})
        port.close = Mock()
    device = SimpleNamespace(vid=usb.VID, pid=usb.PID, device="/dev/ttyACM0",
                             product="Ouman", manufacturer="Ouman")
    with patch.object(usb.list_ports, "comports", return_value=[device]), \
            patch.object(usb.serial, "Serial", return_value=port), \
            patch.object(usb.os.path, "realpath", return_value=device.device), \
            patch.object(usb.time, "sleep"):
        port.open = Mock()
        points = driver.poll({"profile": profile, "device": "/dev/serial/by-id/fake"})
    assert len(points) == 15
    assert points["h2"].value is False and points["h2_target"].value is None
    assert points["h1_supply"].value == 1
    assert all(c.startswith(b"GETVALUE") for c in port.sent)


def test_usb_reject_wrong_firmware_before_measurements(bundle):
    driver = bundle.ouman
    with patch.object(driver.c203_usb, "Session") as session:
        read = session.return_value.__enter__.return_value.struct
        read.side_effect = [{"value": "C203"}, {"value": "3.0.10"}]
        with pytest.raises(ValueError, match="1.5.4"):
            driver.poll({"profile": "c203_usb", "device": "/dev/fake"})
        assert read.call_count == 2


def test_rtu_signed_high_word_first(bundle):
    driver = bundle.ouman
    with patch.object(driver.c203_rtu, "Reader") as reader:
        bus = reader.return_value.__enter__.return_value
        bus.read.side_effect = lambda offset, n: [1] if n == 1 else [65535, 65506]
        points = driver.poll({"profile": "c203_rtu", "device": "/dev/fake",
                              "unit_id": 10, "bridge": True})
        assert points["outdoor"].value == -3
        bus.read.assert_any_call(200, 2)
        bus.read.assert_any_call(261, 1)
        bus.write.assert_not_called()


SOURCE = ("192.0.2.10", 9999)


def test_gateway_expiry_and_model_change(bundle):
    updates = []
    rx = bundle.nibe.Receiver({"profile": "f1355", "host": SOURCE[0]}, updates.append)
    data = frame(0x68, b"\x44\x9c\xce\xff")
    identity = frame(0x6d, b"\x01\x12\x34F1355-28")
    rx.datagram_received(identity + data, ("192.0.2.11", 9999))
    rx.datagram_received(data, SOURCE)
    rx.datagram_received(identity + data[:-1], SOURCE)
    assert not updates
    rx.datagram_received(identity + data, SOURCE)
    assert updates[-1]["outdoor_temperature"].value == -5
    rx.seen["outdoor_temperature"] -= 61
    rx.datagram_received(frame(0x68, b"\x48\x9c\xd2\x00"), SOURCE)
    rx.expire()
    assert updates[-1]["outdoor_temperature"].value is None
    assert updates[-1]["supply_s1"].value == 21
    rx.datagram_received(frame(0x6d, b"\x01\x12\x34F1255-12"), SOURCE)
    rx.datagram_received(data, SOURCE)
    assert all(p.value is None for p in updates[-1].values())


def test_relay_orders_each_register_and_expires_from_source_time(bundle):
    updates = []
    rx = bundle.nibe.Receiver({"profile": "f1345", "host": SOURCE[0]}, updates.append)

    def send(timestamp, values):
        packet = json.dumps({"model": "F1345", "time": timestamp, "values": values})
        rx.datagram_received(packet.encode(), SOURCE)

    with patch.object(bundle.nibe.time, "time", return_value=1000), \
            patch.object(bundle.nibe.time, "monotonic", return_value=200) as clock:
        send(1000, {40004: 2.4})
        send(980, {40004: 1.1, 40067: 3.2})
        send(960, {40004: 0.2})
        send(1000, {40004: None})
        send(1006, {40004: 7})
        assert len(updates) == 2 and updates[-1]["40004"].value == 2.4
        assert updates[-1]["40067"].value == 3.2
        clock.return_value = 240
        rx.expire()
        assert updates[-1]["40067"].value is None
        assert updates[-1]["40004"].value == 2.4
        clock.return_value = 260
        rx.expire()
        assert updates[-1]["40004"].value is None


def test_mac_relay(bundle):
    service = Mock(regs={40004: {}})
    service.session.return_value = {"failed": False, "error": "", "identity": {
        "product": "F1345-30", "qr": "excluded"}}
    service.read.return_value = {40004: -20}
    service.value.return_value = {"value": -2}
    packet = bundle.relay.packet(service)
    assert b"excluded" not in packet
    service.read.assert_called_once_with([40004])
    updates = []
    rx = bundle.nibe.Receiver({"profile": "f1345", "host": SOURCE[0]}, updates.append)
    for data in (b"{}", b"invalid", b"[]", b"x" * 4097,
                 json.dumps({**json.loads(packet), "time": time.time() - 70}).encode()):
        rx.datagram_received(data, SOURCE)
    assert not updates
    rx.datagram_received(packet, SOURCE)
    assert updates[-1]["40004"].value == -2
    service.session.return_value["failed"] = True
    with pytest.raises(RuntimeError):
        bundle.relay.packet(service)


def test_eh203_native_monitoring_only(bundle):
    driver = bundle.ouman
    fixture = Path(__file__).parents[1] / "tools/eh203_panel/simulated.json"
    blocks = {r["id"]: bytes.fromhex(r["rx"])[5:-1] for r in json.loads(fixture.read_text())["frames"]}
    data = {"profile": "eh203_native", "device": "/dev/fake", "allow_writes": True}
    with patch.object(driver.SerialClient, "read", side_effect=blocks.__getitem__):
        points = driver.poll(data)
    assert points["outdoor"].value == -4.1
    assert points["dhw_return_fault"].binary and points["dhw_return_fault"].value
    assert points["firmware"].value == "2.15"
    assert not any(p.setting for p in points.values())
    with pytest.raises(ValueError, match="disabled"):
        driver.write(data, "l1_room_target", 21.6, 21.5)


def test_lampoassa_203gt_has_no_controls(bundle):
    profile = bundle.profiles.GT_PROFILE
    path = Path(__file__).parent / "fixtures/ouman_eh203/203gt.json"
    blocks = {r["id"]: bytes.fromhex(r["rx"])[5:-1] for r in json.loads(path.read_text())["frames"]}
    data = {"profile": profile, "device": "/dev/fake-203gt", "allow_writes": True}
    driver = bundle.ouman
    entry = SimpleNamespace(data=data, options={"allow_writes": True})
    assert bundle.profiles.connection(entry)["allow_writes"] is False
    assert bundle.profiles.endpoint(data) == bundle.profiles.endpoint({**data, "profile": "eh203_native"})
    assert driver.comparable(data) is None
    with patch.object(driver.SerialClient, "read", side_effect=blocks.__getitem__):
        points = driver.poll(data)
    assert not any(p.setting for p in points.values())
    assert points["tank_top"].unit == "°C" and points["tank_top"].value == 52.0
    assert points["compressor_hours"].state_class == "total_increasing"
    assert points["heater_hours"].unit == "h"
    assert points["compressor_running"].binary and points["electric_heater_on"].binary
    assert points["electric_heater_on"].attributes["quality"] == "inferred_inverted"
    with pytest.raises(ValueError, match="disabled"):
        driver.write(data, "l1_room_target", 21.6, 21.5)


def test_ouflex_a_is_read_only_even_with_writable_map(bundle):
    driver = bundle.ouman
    doc = {"schema_version": 1, "identity": {"model": "Ouflex A", "application": "Test", "firmware": "1"},
           "points": [{"key": "temp", "name": "Test", "address_base": 1, "address": 101,
                       "kind": "s32", "decimals": 1, "unit": "°C", "entity": "number",
                       "access": "RW", "minimum": -10, "maximum": 30, "source": "synthetic"}]}
    data = dict(profile="ouflex_a", host="monitor.invalid", port=502, unit_id=1,
                map_json=json.dumps(doc), allow_writes=True)
    assert bundle.profiles.endpoint(data) == "tcp:monitor.invalid:502:1"
    entry = SimpleNamespace(data=data, options={"allow_writes": True})
    assert bundle.profiles.connection(entry)["allow_writes"] is False
    assert driver.comparable(data) is None
    with patch.object(driver, "tcp_client") as build:
        bus = build.return_value
        bus.identify.return_value = {"objects": {"0": "Ouman", "1": "Ouflex A"}}
        bus.read.return_value = [65535, 65501]
        point = driver.poll(data)["temp"]
        bus.read.assert_called_once_with(100, 2, 3)
        assert point.value == -3.5 and point.setting is None
        with pytest.raises(ValueError, match="disabled"):
            driver.write(data, "temp", 10, -3.5)
        bus.read.reset_mock()
        for objects in ({}, {"0": "Ouman", "1": "Ouflex"}, {"0": "Other", "1": "Ouflex A"}):
            bus.identify.return_value = {"objects": objects}
            with pytest.raises(driver.OuflexIdentityError):
                driver.poll(data)
        bus.identify.side_effect = driver.modbus.ModbusError("No identification")
        with pytest.raises(driver.OuflexIdentityError):
            driver.poll(data)
        bus.read.assert_not_called()
        bus.write.assert_not_called()


def test_airfi_packaged_profile(bundle):
    driver = bundle.ouman
    data = dict(profile="airfi60", host="airfi.invalid", port=502, unit_id=1)
    assert bundle.profiles.endpoint(data) == "tcp:airfi.invalid:502:1"
    assert driver.comparable(data) == {"fan_level": "Current fan level (1 to 5)"}
    inputs = {1: 150, 2: 302, 3: 250, 4: 65500, 6: 214, 7: 66, 8: 172, 23: 37, 24: 3, 28: 170}
    holding = {1: 3, **dict.fromkeys(range(35, 45), 50)}
    with patch.object(driver, "tcp_client") as build_client:
        bus = build_client.return_value
        bus.read.side_effect = lambda a, n, f: [
            (inputs if f == 4 else holding).get(i, 0) for i in range(a, a+n)]
        points = driver.poll(data)
        assert points["outdoor"].value == -3.6
        assert points["extract_5"].value == 50
        assert not any(p.setting for p in points.values())
        with pytest.raises(ValueError):
            driver.write(data, "fan_level", 2, 3)
        data["allow_writes"] = True
        for requested, reported in [(0, 0), (3, 2)]:
            holding[1], inputs[24] = requested, reported
            with pytest.raises(ValueError, match="stable"):
                driver.reading(data, "fan_level")
        holding[1] = inputs[24] = 3
        assert driver.reading(data, "fan_level") == 3
        assert [p.key for p in driver.poll(data).values() if p.setting] == ["fan_level"]
        with pytest.raises(ValueError):
            driver.write(data, "extract_3", 51, 50)
        bus.write.assert_not_called()

        def apply(a, values, function):
            assert (a, values, function) == (1, [2], 6)
            holding[1] = inputs[24] = values[0]

        bus.write.side_effect = apply
        assert driver.write(data, "fan_level", 2, 3) == 2
        bus.write.assert_called_once()


def service_controller(bundle, profile="A203"):
    service = importlib.import_module("open_hvac.service")
    visit = service.Visit()
    visit.last_poll = time.monotonic()
    target = bundle.profiles.Point("target", "Setpoint", 21.3, "°C",
                                   setting=bundle.profiles.Setting(5, 50, 0.1))
    coordinator = SimpleNamespace(
        connection={"profile": profile, "host": "private-host", "allow_writes": True},
        config_entry=SimpleNamespace(title="Controller", options={"allow_writes": True}),
        last_update_success=True, data={"target": target}, visit=visit)
    return coordinator


@pytest.mark.parametrize("target", [True, float("nan"), float("inf"), 0, 51, 21.3, 21.35, "21.4", 2**64])
def test_visit_rejects_bad_target_before_io(bundle, target):
    c = service_controller(bundle)
    with pytest.raises(ValueError):
        c.visit.prepare(c, object(), "target", 21.3, target)
    assert c.visit.pending is None


def test_visit_is_bound_to_connection_owner_and_latest_reading(bundle):
    c = service_controller(bundle)
    visit = c.visit
    owner = object()

    def preview():
        return visit.prepare(c, owner, "target", 21.3, 21.4)["token"]

    first, token = preview(), preview()
    visit.expire(first)
    with pytest.raises(ValueError):
        visit.consume(c, owner, first)
    with pytest.raises(ValueError):
        visit.consume(c, object(), token)
    assert visit.consume(c, owner, token).target == 21.4
    with pytest.raises(ValueError):
        visit.consume(c, owner, token)
    token = preview()
    with patch("time.monotonic", return_value=time.monotonic() + 46), pytest.raises(ValueError):
        visit.consume(c, owner, token)
    token = preview()
    c.config_entry.options["allow_writes"] = False
    with pytest.raises(ValueError):
        visit.consume(c, owner, token)
    assert not visit.snapshot(c)["points"][0]["control"]
    c.config_entry.options["allow_writes"] = True
    token = preview()
    c.data.clear()
    with pytest.raises(ValueError):
        visit.consume(c, owner, token)


def test_visit_failed_and_stale_samples_are_hidden(bundle):
    c = service_controller(bundle)
    for success, state in [(False, "failed"), (True, "stale")]:
        c.last_update_success = success
        c.visit.last_poll = time.monotonic() - 92
        result = c.visit.snapshot(c)
        assert result["state"] == state and result["points"][0]["value"] is None
        assert "private" not in json.dumps(result)
        with pytest.raises(ValueError):
            c.visit.prepare(c, object(), "target", 21.3, 22)
    for i in range(55):
        c.visit.record("target", i, i+1, True)
    assert len(c.visit.history) == 50 and c.visit.history[0]["before"] == 5


def test_visit_telemetry_and_separate_alarm_flags(bundle):
    Point = bundle.profiles.Point
    c = service_controller(bundle, "f1345")
    c.data = {}
    assert c.visit.snapshot(c)["state"] == "waiting"
    c.data = {"45001": Point("45001", "Alarm", None)}
    assert c.visit.snapshot(c)["state"] == "stale"
    c.data["45001"] = Point("45001", "Alarm", 3)
    snapshot = c.visit.snapshot(c)
    assert snapshot["state"] == "online" and snapshot["points"][0]["alert"]
    assert snapshot["access"] == "monitor"
    c = service_controller(bundle, "ouflex_a")
    c.data["pending"] = Point("pending", "Alarm", False, attributes={
        "active": False, "unacknowledged": True, "error": "private"})
    view = c.visit.snapshot(c)
    assert "private" not in json.dumps(view)
    assert view["points"][1]["pending"] and not view["points"][1]["alert"]
    with pytest.raises(ValueError):
        c.visit.prepare(c, object(), "target", 21.3, 21.4)


def test_visit_airfi_preflight_uses_the_driver_guards(bundle):
    c = service_controller(bundle, "airfi60")
    airfi = bundle.ouman.airfi
    Point = bundle.profiles.Point
    c.data = {k: Point(k, k, 0) for k in (*airfi.OTHER, *airfi.FLAGS)}
    c.data.update(humidity=Point("humidity", "Humidity", 40), fan_request=Point("fan_request", "Request", 3),
                  fan_level=Point("fan_level", "Fan", 3, setting=bundle.profiles.Setting(1, 5, 1, "select", airfi.LEVELS)))
    owner = object()
    token = c.visit.prepare(c, owner, "fan_level", 3, 4)["token"]
    c.data["emergency"] = Point("emergency", "Emergency stop", True)
    assert "alarm" in c.visit.snapshot(c)["restriction"]
    with pytest.raises(ValueError):
        c.visit.consume(c, owner, token)
    with pytest.raises(ValueError):
        c.visit.prepare(c, owner, "fan_level", 3, 4)


def test_visit_ouflex_control_types(bundle):
    service = importlib.import_module("open_hvac.service")
    switch = bundle.profiles.Setting(0, 1, 1, "switch")
    select = bundle.profiles.Setting(1, 5, 1, "select", {"1": "Auto", "5": "Off"})
    assert service.accepts(switch, 0) and not service.accepts(switch, 0.5)
    assert service.accepts(select, 5) and not service.accepts(select, 2)


def test_followup_requires_independent_observation_and_never_promotes_a_failed_write(bundle):
    c = service_controller(bundle, "eh800")
    visit = c.visit
    visit.record("target", 21, 21.3, True)
    frozen = visit.snapshot(c)
    visit.observe(c.data, set())  # EH-800 settings reused during a measurement-only poll
    assert visit.history[-1]["followup"] == "waiting"
    visit.observe(c.data, {"target"})
    assert visit.history[-1]["followup"] == "matched"
    assert frozen["history"][-1]["followup"] == "waiting"
    visit.record("target", 21.3, 21.5, True)
    visit.observe(c.data, {"target"})
    visit.record("target", 21.3, 21.7, True)
    visit.record("target", 21.7, 21.3, False)
    visit.observe(c.data, {"target"})
    assert [r["followup"] for r in visit.history] == ["matched", "different", "superseded", "unconfirmed"]


def test_visit_rejects_recovered_or_renamed_preview(bundle):
    c = service_controller(bundle)
    owner = object()
    token = c.visit.prepare(c, owner, "target", 21.3, 22)["token"]
    c.visit.observe({"target": bundle.profiles.Point("target", "Setpoint", 22.5,
                                                     setting=c.data["target"].setting)}, {"target"})
    c.visit.observe(c.data, {"target"})
    with pytest.raises(ValueError):
        c.visit.consume(c, owner, token)
    token = c.visit.prepare(c, owner, "target", 21.3, 22)["token"]
    c.config_entry.title = "Renamed"
    with pytest.raises(ValueError):
        c.visit.consume(c, owner, token)
    c.visit.writing = True
    assert c.visit.snapshot(c)["restriction"]
    with pytest.raises(ValueError):
        c.visit.prepare(c, owner, "target", 21.3, 22)
