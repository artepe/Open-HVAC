"""Offline polls through the production decoders. No ports are opened."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from custom_components.ouman_eh800.ouman import OumanUSB
from ouman_native.protocol import read_request, read_response
from ouman_native.serial_client import Client
from tools.logger import Point
from tools.logger.readers import MODELS, read


def replay(model, fixture):
    rows = json.loads((Path(__file__).parent / "fixtures" / fixture).read_text())["frames"]
    replies = {}
    for row in rows:
        replies.setdefault(row["id"], bytes.fromhex(row["rx"]))

    def exchange(client, address, request, decoder=None):
        assert request == read_request(address)
        assert address in replies
        assert decoder is None
        return (client.response_decoder or read_response)(replies[address], address)

    with patch.object(Client, "_exchange", exchange):
        return read(model, "fixture")


def test_eh203_physical_sample():
    points = replay("eh203", "ouman_eh203/physical_218.json")
    assert points["outdoor"] == Point(2.6, "°C", "trend_map")
    assert points["l1_supply"] == Point(43.7, "°C", "trend_map")
    assert points["l2_supply"] == Point(None, "°C", "sensor_fault_marker")
    assert points["dhw_return"] == Point(None, "°C", "zero_ambiguous")
    assert points["l1_room_target"].value == 21.5
    assert points["digital_input_1"].value is True
    assert all(type(p.value) in (float, int, bool, type(None)) for p in points.values())
    assert {"firmware", "l1_motor", "l1_curve", "message_hint"}.isdisjoint(points)


def test_gt_profile_is_explicit_and_counters_are_hours():
    fixture = "ouman_eh203/203gt.json"
    with pytest.raises(ValueError):
        replay("eh203", fixture)
    with pytest.raises(ValueError):
        replay("203gt", "ouman_eh203/physical_218.json")
    points = replay("203gt", fixture)
    assert points["tank_top"] == Point(52, "°C", "panel_match")
    assert points["compressor_hours"] == Point(3419, "h", "panel_match")
    assert points["heater_hours"] == Point(15, "h", "panel_match")
    assert points["relay_2"].value is True
    assert "electric_heater_on" not in points


def test_eh201v_physical_sample():
    points = replay("eh201v", "ouman_eh201v/frames.json")
    assert points["dhw_supply"] == Point(None, "°C", "sensor_fault_marker")
    assert points["dhw_return"] == Point(None, "°C", "zero_ambiguous")
    assert points["dhw_valve_position"] == Point(30, "%", "verified_route")
    assert points["digital_input_2"].value is True
    assert {"device", "raw", "status_word"}.isdisjoint(points)


INFO = "Device: OUMAN EH-800B V3.1.3\r\nSerial Number: 12345678\r\nActuator:\r\nSerial Number: 87654321"
USB = SimpleNamespace(device="fixture", vid=0xEB03, pid=0x0920)


@pytest.mark.parametrize("model", ["EH-800", "EH-800B"])
def test_usb_reads_only_identified_measurements(model):
    rows = ["20.0 C"] * 28
    rows[0], rows[8], rows[9], rows[11] = "40.5 C", "41 C", "-12.3 c", "-999 C"
    rows[14], rows[15], rows[24], rows[25], rows[27] = "51 %", "50 %", "0 %", "101 %", "0 dig"
    with patch("serial.tools.list_ports.comports", return_value=[USB]), patch.object(
            OumanUSB, "_command", side_effect=[INFO.replace("EH-800B", model), "\n".join(rows)]) as command:
        points = read("eh800", "fixture")
    assert [call.args[0] for call in command.call_args_list] == ["DEVINFO", "MEASUREMENTS"]
    assert len(points) == 28 and "12345678" not in str(points)
    assert points["l1_target"] == Point(40.5, "°C")
    assert points["l1_supply"] == Point(41, "°C")
    assert points["outdoor"] == Point(-12.3, "°C")
    assert points["measurement_12"] == Point(None, "°C", "out_of_range")
    assert points["l1_valve_position"] == Point(50, "%")
    assert points["measurement_26"] == Point(None, "%", "out_of_range")
    assert points["digital_input_1"].value is False


def test_usb_rejects_wrong_device_or_incomplete_layout():
    with patch("serial.tools.list_ports.comports", return_value=[]), patch.object(OumanUSB, "_command") as cmd:
        with pytest.raises(ValueError):
            read("eh800", "fixture")
        cmd.assert_not_called()
    with patch("serial.tools.list_ports.comports", return_value=[USB]):
        for info in (INFO.replace("EH-800B", "C203"), INFO.replace("12345678", "00000000"), "Actuator:\n" + INFO):
            with patch.object(OumanUSB, "_command", side_effect=[info]), pytest.raises(ValueError):
                read("eh800", "fixture")
        with patch.object(OumanUSB, "_command", side_effect=[INFO] + ["1 C\n"] * 3), pytest.raises(OSError):
            read("eh800", "fixture")
        with patch.object(OumanUSB, "_command", side_effect=[INFO, "1 C\n" * 28]), pytest.raises(ValueError):
            read("eh800", "fixture")


def test_explicit_selection_and_error_privacy():
    with patch("serial.Serial") as port:
        for model in MODELS:
            for name in ("", "auto", "  ", "socket://example"):
                with pytest.raises(ValueError):
                    read(model, name)
        with pytest.raises(ValueError):
            read("unknown", "fixture")
        port.assert_not_called()
    with patch.object(Client, "read", side_effect=OSError("sensitive path")), pytest.raises(OSError) as exc:
        read("eh203", "fixture")
    assert "sensitive" not in str(exc.value)
    with patch.object(Client, "read", side_effect=TypeError("coding error")), pytest.raises(TypeError):
        read("eh203", "fixture")
