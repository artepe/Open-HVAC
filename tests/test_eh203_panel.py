"""Simulated native frames and offline panel behavior. No device required."""
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from ouman_native.protocol import ProtocolError, checksum, read_request
from tools.eh203_analyze import size
from tools.eh203_panel import display
from tools.eh203_panel.__main__ import Monitor
from test_ouman_native import Port

fixture = Path(display.__file__).with_name("simulated.json")


def frame(address, payload):
    body = bytes([2, len(payload) + 2, 0, address]) + payload
    return bytes([2]) + body + bytes([checksum(body)])


def replies():
    frames = {k: frame(k, bytes(size(k))) for k in display.ALLOWED}
    frames.update({row["id"]: bytes.fromhex(row["rx"])
                   for row in json.loads(fixture.read_text())["frames"]})
    frames[41] = frame(41, bytes.fromhex("0e10"))
    frames[26] = frame(26, bytes.fromhex("865a"))
    return frames


def read(frames, previous=None):
    port = Port(lambda req: frames[req[4]])
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.sleep"), \
            patch("ouman_native.serial_client.usb_serial", return_value=None):
        data, clock, diag = display.sample("/dev/fake", previous)
    assert port.closed
    assert all(req == read_request(req[4]) and req[4] in display.ALLOWED for req in port.writes)
    return data, [req[4] for req in port.writes]


def test_two_rounds_and_identity_change():
    frames = replies()
    data, ids = read(frames)
    assert ids == [1, *display.FAST, *display.SLOW, 1]
    assert 46 not in ids
    assert read(frames, data)[1] == [1, *display.FAST, 1]
    frames[1] = frame(1, b"abcd"+data[1][4:])
    assert read(frames, data)[1] == ids


def test_view_hides_identity_fault_and_invalid_clock():
    data, _ = read(replies())
    view = display.describe(data, datetime.now().astimezone())
    assert view["clock"] is None
    assert 1 not in view["raw"]
    assert view["points"]["t11"]["value"] == 36.0
    assert view["points"]["l2_supply"]["value"] is None
    assert len(view["fields"]) == 88
    assert view["programs"] == []
    assert display.trend_row(view)["dhw_return"] is None


def test_schedule_lists_both_relay_blocks():
    frames = replies()
    times, events = bytearray(31), bytearray(31)
    times[1:3] = (600).to_bytes(2, "big")
    events[0], events[14] = 64, 0x13
    frames[10], frames[11] = frame(10, bytes(times)), frame(11, bytes(events))
    data, _ = read(frames)
    program, = display.describe(data, datetime.now().astimezone())["programs"]
    assert (program["time"], program["days"], program["name"], program["action"]) == ("10:00", ["Sun"], "Relay 1", "on")


def test_rejection_and_framing():
    frames = replies()
    frames[66] = bytes.fromhex("02 05 02 00 ff 06")
    data, _ = read(frames)
    assert len(display.describe(data, datetime.now())["fields"]) == 79
    for bad in (read_request(18), frames[24], frame(18, b"X"), frames[18][:-1]+b"\x00"):
        with pytest.raises(ProtocolError):
            display.checked(bad, 18)
    with pytest.raises(ProtocolError):
        display.checked(frame(46, b"x"), 46)


def test_failed_reconnect_keeps_only_last_complete_batch(tmp_path):
    monitor = Monitor(str(tmp_path))
    data, _ = read(replies())
    with patch("tools.eh203_panel.__main__.sample", return_value=(data, None, {})):
        monitor.poll()
    with patch("tools.eh203_panel.__main__.sample", side_effect=TimeoutError):
        monitor.poll()
    snapshot = monitor.snapshot()
    assert snapshot["error"] and snapshot["rounds"] == 1
    assert len(snapshot["history"]) == 1 and snapshot["attempts"] == 2
    assert snapshot["view"]["time"] == snapshot["history"][0]["time"]


def test_demo_offline_and_labelled():
    with patch("serial.Serial", side_effect=AssertionError("serial access in demo")):
        result = display.demo()
        state = Monitor(None, result, paused=True).snapshot()
    assert state["demo"] and state["paused"] and not state["usb"]
    assert state["view"] is None and state["history"] == []
    assert len(result["history"]) == 7
    assert len(result["view"]["fields"]) == 88
    assert [ev["time"] for ev in result["view"]["programs"]] == ["22:00", "06:00"]


def test_wrong_controller_and_mid_cycle_swap():
    frames = replies()
    original = frames[1][5:-1]
    with pytest.raises(ProtocolError):
        read({**frames, 1: frame(1, bytes(31))})
    identity = iter((original, b"xyz0" + original[4:]))
    with patch.object(display.Client, "read",
                      side_effect=lambda k: next(identity) if k == 1 else frames[k][5:-1]):
        with pytest.raises(ProtocolError, match="changed"):
            display.sample("/dev/fake")
