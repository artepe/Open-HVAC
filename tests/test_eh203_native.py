"""Offline regression tests. No physical serial access in this module."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from ouman_native import eh203
from ouman_native.protocol import ProtocolError, read_request, read_response
from test_ouman_native import Port

FIXTURE = Path(__file__).parents[1] / "tools/eh203_panel/simulated.json"
FRAMES = {row["id"]: bytes.fromhex(row["rx"]) for row in json.loads(FIXTURE.read_text())["frames"]}
DATA = {k: read_response(v, k, alternate_status=2) for k, v in FRAMES.items()}


def test_point_map_and_curves():
    points = eh203.decode(DATA)
    assert points["firmware"].value == "2.15"
    assert points["outdoor"].value == -4.1
    assert points["l1_supply"].value == 35.5
    assert points["l2_supply"].value == 38.5
    assert points["dhw_supply"].value == 55.4
    assert points["dhw_return"].value is None
    assert points["dhw_return_fault"].value is True
    assert points["l1_room_target"].value == 21.5
    assert points["l2_room_target"].value == 20.5
    assert points["dhw_target"].value == 58
    assert points["l1_valve_command"].value == 32
    assert points["l2_valve_command"].value is None
    assert points["l2_valve_command"].quality == "no_voltage_mode"
    assert points["dhw_valve_command"].value == 41
    assert points["digital_input_3"].value is True
    assert points["relay_1"].value is True
    assert points["relay_2"].value is False
    assert points["l1_curve"].value == "-20→55, -10→47, 0→38, 10→29, 20→21"
    assert points["l2_curve"].value == "-20→46, 0→33, 20→20"
    assert "alarms" not in points


def test_bad_data_not_exposed():
    data = {**DATA, 18: bytes(2), 26: bytes(2), 49: b"\x65", 65: bytes(31)}
    points = eh203.decode(data)
    assert points["outdoor"].value == 0
    assert points["l2_supply"].value is None and points["l2_supply_fault"].value is None
    assert points["l1_valve_command"].value is None
    assert points["l1_curve"].value is None
    del data[65]
    assert eh203.decode(data)["l1_curve"].quality == "legacy_candidate"
    with pytest.raises(ProtocolError):
        eh203.decode({**DATA, 13: bytes(30)})


def test_paced_read_only_session(monkeypatch):
    port = Port(lambda req: FRAMES[req[4]])
    monkeypatch.setattr("ouman_native.serial_client.usb_serial", lambda path: None)
    with patch("serial.Serial", return_value=port) as factory, patch(
            "ouman_native.serial_client.sleep") as delay:
        assert eh203.snapshot("/dev/fake")["outdoor"].value == -4.1
    factory.assert_called_once_with("/dev/fake", 4800, bytesize=8, parity="N", stopbits=1,
                                    timeout=0, write_timeout=1, xonxoff=False, rtscts=False,
                                    dsrdtr=False, exclusive=True)
    expected = (1, 18, 20, 26, 24, 25, 45, 49, 50, 51, 12, 13, 14, 15, 16, 65, 66)
    assert port.writes == [read_request(k) for k in expected]
    assert port.closed
    assert sum(c.args[0] > .4 for c in delay.call_args_list) == len(expected)


@pytest.mark.parametrize("reply", [b"\x00", read_request(1), FRAMES[18], FRAMES[1][:-1] + b"\xff",
                                   bytes.fromhex("02 05 02 00 ff 06")])
def test_bad_first_answer_stops_without_retry(reply):
    port = Port(lambda _: reply)
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.usb_serial"), \
            patch("ouman_native.serial_client.sleep"), pytest.raises(ProtocolError):
        eh203.snapshot("/dev/fake")
    assert port.closed and port.writes == [bytes.fromhex("02 81 02 00 01 84")]


def test_busy_line_does_not_transmit():
    port = Port(lambda _: b"")
    port.queue.extend(b"noise")
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.usb_serial"), \
            patch("ouman_native.serial_client.sleep"), pytest.raises(ProtocolError, match="traffic"):
        eh203.snapshot("/dev/fake")
    assert port.closed and not port.writes


def test_different_model_and_explicit_device_only():
    with patch.object(eh203.Client, "read", return_value=bytes(4) + b"201V" + bytes(23)) as read:
        with pytest.raises(ProtocolError):
            eh203.snapshot("/dev/fake")
        read.assert_called_once_with(1)
    with pytest.raises(ValueError):
        eh203.snapshot("auto")


def test_curve_rejection_is_distinct_from_corruption():
    def reply(address):
        from ouman_native.protocol import Rejected
        if address == 65:
            raise Rejected()
        return DATA[address]
    with patch.object(eh203.Client, "read", side_effect=reply):
        points = eh203.snapshot("/dev/fake")
        assert points["l1_curve"].quality == "legacy_candidate"
        assert points["l2_curve"].quality == "external_map"
    with patch.object(eh203.Client, "read", side_effect=lambda i: b"" if i == 65 else DATA[i]):
        with pytest.raises(ProtocolError, match="ID 65"):
            eh203.snapshot("/dev/fake")


def test_physical_218_status_sequence_and_values():
    path = Path(__file__).parent / "fixtures/ouman_eh203/physical_218.json"
    rows = json.loads(path.read_text())["frames"]
    data = {}
    for row in rows:
        k = row["id"]
        assert read_request(k) == bytes.fromhex(row["tx"])
        data[k] = eh203.response(bytes.fromhex(row["rx"]), k)
    points = eh203.decode(data)
    assert points["firmware"].value == "2.18"
    assert points["outdoor"].value == 2.6
    assert points["l1_supply"].value == 43.7
    assert points["l2_supply_fault"].value is True
    assert points["l2_supply"].value is None
    assert points["dhw_supply"].value == 55.1
    assert points["dhw_valve_command"].value == 8
    assert points["l1_valve_command"].value is None
    assert points["l1_curve"].value == "-20→60, -10→53, 0→46, 10→33, 20→20"
    assert points["l2_curve"].value == "-20→62, -10→52, 0→42, 10→31, 20→20"
    for status in (0x03, 0x81, 0x82):
        body = bytes([status, 4, 0, 18, 1, 4])
        with pytest.raises(ProtocolError):
            eh203.response(b"\x02" + body + bytes([sum(body) % 256]), 18)
    with pytest.raises(ProtocolError):
        eh203.identify(data[1][:7] + b"G" + data[1][8:])
