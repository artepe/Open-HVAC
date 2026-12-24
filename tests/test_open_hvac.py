"""Exercise the actual release files without needing Home Assistant or hardware."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from tools.ctc.simulator import ALARM, Simulator
from tools.release.build_releases import build, tracked
from tools.release.check_ha import frame
from test_c203_usb import FakePort, VALUES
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
        yield SimpleNamespace(
            root=root,
            ouman=importlib.import_module("open_hvac.ouman"),
            profiles=importlib.import_module("open_hvac.profiles"),
            nibe=importlib.import_module("open_hvac.nibe"),
            relay=importlib.import_module("ha_relay"),
        )


def test_package(bundle):
    component = bundle.root / "custom_components/open_hvac"
    assert len(bundle.profiles.PROFILES) == 16
    assert json.loads((component / "manifest.json").read_text())["domain"] == "open_hvac"
    assert (component / "translations/en.json").read_bytes() == (component / "strings.json").read_bytes()
    guides = list((bundle.root / "guides").glob("*.pdf"))
    assert len(guides) == 19 and all(g.read_bytes().startswith(b"%PDF-") for g in guides)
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
            bundle.profiles.ouflex_points(json.dumps(doc))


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


@pytest.fixture
def ctc(bundle):
    """A simulated CTC pump and the connection that Home Assistant would have to it."""
    with Simulator() as pump, patch.object(bundle.ouman.ctc.ctc_bms.time, "sleep"):
        thread = threading.Thread(target=pump.serve_forever, args=(.01,), daemon=True)
        thread.start()
        host, port = pump.server_address
        yield pump, {"profile": "ctc", "host": host, "port": port, "unit_id": 1}
        pump.shutdown()
        thread.join()


def test_ctc_is_for_monitoring_by_default(bundle, ctc):
    pump, data = ctc
    points = bundle.ouman.poll(data)
    assert bundle.profiles.endpoint(data) == f"tcp:127.0.0.1:{data['port']}:1"
    assert points["outdoor"].value == -8.3 and points["hp1_status"].value == "Heating"
    assert points["alarm"].value is False and points["alarms"].value == "Nothing active"
    assert points["hs1_inclination"].value == 45 and points["hot_water_mode"].value == "Normal"
    assert {key: (points[key].device_class, points[key].state_class)
            for key in ("outdoor", "hp1_energy", "hs1_inclination", "hs1_adjustment", "status")} == {
        "outdoor": ("temperature", "measurement"), "hp1_energy": ("energy", "total_increasing"),
        "hs1_inclination": ("temperature", None), "hs1_adjustment": ("temperature_delta", None),
        "status": (None, None)}
    assert not any(point.setting or point.options for point in points.values())
    assert "hp2_status" not in points and "hs1_max_flow" not in points
    pump.alarms, pump.infos = ALARM[0] * 12, ALARM[1]
    points = bundle.ouman.poll(data)
    assert points["alarm"].value is True and len(points["alarms"].value) == 255
    assert points["information"].value == "I002 Heating system 1 off, I003 Cooling active"
    with pytest.raises(ValueError, match="disabled"):
        bundle.ouman.write(data, "hs1_inclination", 46, 45)
    pump.words = dict.fromkeys(pump.words, 0)  # Another device that answers
    with pytest.raises(OSError, match="in use"):
        bundle.ouman.poll(data)


def test_ctc_changes(bundle, ctc):
    pump, data = ctc
    driver, refused = bundle.ouman, bundle.ouman.ctc.ctc_bms.Refused
    data["allow_writes"] = True
    points = driver.poll(data)
    assert points["hs1_inclination"].setting == (25, 85, 1) and not points["hs1_inclination"].options
    assert points["extra_hot_water"].setting == (0, 10, .5)
    assert points["extra_hot_water"].device_class == "duration"
    assert points["hs1_night_room"].setting == (-10, 0, 1)
    assert points["hs1_night_room"].device_class == "temperature_delta"
    assert points["hot_water_mode"].options == ("Economy", "Normal", "Comfort")
    assert {key for key, point in points.items() if point.setting} == {
        key for key in driver.ctc.ctc_bms.LIMITS if key in points}
    assert driver.write(data, "hs1_inclination", 46.0, 45.0) == 46
    assert driver.write(data, "hot_water_mode", "Comfort", "Normal") == "Comfort"
    with pytest.raises(refused, match="Nothing was written"):
        driver.write(data, "hs1_inclination", 47, 45)
    with patch.object(pump, "reply", side_effect=lambda function, body: (
            bytes((144, 4)) if function == 16 else type(pump).reply(pump, function, body))):
        with pytest.raises(OSError, match="not confirmed .refused, exception 4"):
            driver.write(data, "hs1_inclination", 47, 46)


def test_ctc_changes_are_limited(bundle, ctc):
    pump, data = ctc
    driver, refused = bundle.ouman, bundle.ouman.ctc.ctc_bms.Refused
    data["allow_writes"] = True
    with patch.object(driver.ctc.time, "monotonic", return_value=1000) as clock:
        for number in range(driver.ctc.CHANGES_A_DAY):
            driver.write(data, "hs1_inclination", 46 + number, 45 + number)
        with pytest.raises(refused, match="24 hours"):
            driver.write(data, "hs1_inclination", 56, 55)
        assert driver.write(data, "hs1_inclination", 55, 55) == 55  # Nothing to change
        assert driver.poll(data)["hs1_inclination"].value == 55
        clock.return_value += 24 * 3600
        assert driver.write(data, "hs1_inclination", 56, 55) == 56
