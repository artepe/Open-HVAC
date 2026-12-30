"""Replay the 203GT report with synthetic frames. No hardware is opened."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from ouman_native import eh203
from ouman_native.protocol import ProtocolError, read_request
from test_ouman_native import Port

FILE = Path(__file__).parent / "fixtures/ouman_eh203/203gt.json"
FRAMES = {r["id"]: bytes.fromhex(r["rx"]) for r in json.loads(FILE.read_text())["frames"]}
DATA = {k: eh203.response(v, k, gt=True) for k, v in FRAMES.items()}


def test_gt_paced_session():
    port = Port(lambda req: FRAMES[req[4]])
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.usb_serial"), \
            patch("ouman_native.serial_client.sleep") as delay:
        points = eh203.snapshot("/dev/fake", gt=True)
    ids = (1, 18, 20, 26, 24, 25, 45, 49, 50, 51, 12, 13, 14, 15, 16, 33, 34, 41, 59, 58, 1)
    assert port.writes == [read_request(k) for k in ids]
    assert sum(c.args[0] > .4 for c in delay.call_args_list) == len(ids)
    assert port.closed
    assert "message_hint" not in points
    expected = {"outdoor": 1.3, "l1_supply": 28.9, "l2_supply": 30, "l1_target": 30,
                "l2_target": 31, "l1_room_target": 21.5, "l2_room_target": 21.5,
                "dhw_target": 55, "l1_valve_command": 25, "l2_valve_command": 30,
                "tank_top": 52, "tank_bottom": 48.5, "hot_gas": 95.1,
                "compressor_hours": 3419, "heater_hours": 15}
    for key, value in expected.items():
        assert points[key].value == value, key
    assert points["dhw_supply_fault"].value is True
    assert points["dhw_return"].value is None
    assert points["l1_curve"].value == "-20→36, 0→29, 20→21"
    assert points["l2_curve"].value == "-20→34, 0→28, 20→20"


def test_gt_strict_identity_and_explicit_selection():
    identity = DATA[1]
    assert eh203.identify(identity, gt=True) == {
        "model": "EH-203T", "firmware": "0.47", "build_date": "May 18 11"}
    standard = identity[:7] + b" \xd8" + identity[9:]
    for gt, reply in [(False, identity), (True, standard), (True, identity[:8] + b"\xd8" + identity[9:]),
                      (True, identity[:-1]), (False, identity[:7] + b" " + identity[8:])]:
        with patch.object(eh203.Client, "read", return_value=reply) as read, pytest.raises(ProtocolError):
            eh203.snapshot("/dev/fake", gt=gt)
        read.assert_called_once_with(1)
    with pytest.raises(ProtocolError):
        eh203.decode(DATA)
    with patch.object(eh203.Client, "read", side_effect=[*DATA.values(), b"\x01" + identity[1:]]), \
            pytest.raises(ProtocolError, match="identity changed"):
        eh203.snapshot("/dev/fake", gt=True)


@pytest.mark.parametrize("address", (33, 34, 41, 58, 59))
def test_gt_only_ids_and_bad_frames(address):
    assert address not in eh203.SIZES
    with pytest.raises(ProtocolError):
        eh203.response(FRAMES[address], address)
    with pytest.raises(ProtocolError):
        eh203.decode({**DATA, address: b"\x01"}, gt=True)
    with pytest.raises(ProtocolError):
        eh203.response(FRAMES[address][:-1] + bytes([FRAMES[address][-1] ^ 1]), address, gt=True)


def test_gt_quality_and_unsigned_hours():
    points = eh203.decode({**DATA, 33: bytes.fromhex("865a"), 34: b"\0\0", 41: b"\xff\x9c",
                           59: b"\xff\xfe", 58: b"\0\0"}, gt=True)
    assert points["tank_top"].value is None and points["tank_top_fault"].value is True
    assert points["tank_bottom"].value is None and points["tank_bottom_fault"].value is None
    assert points["hot_gas"].value == -1 and points["hot_gas_fault"].value is False
    assert points["compressor_hours"].value == 65534 and points["heater_hours"].value == 0


@pytest.mark.parametrize("bits", (0, 8, 16, 24))
def test_gt_status_aliases_keep_raw_relays(bits):
    p = eh203.decode({**DATA, 45: bytes([254, bits])}, gt=True)
    assert p["compressor_running"].value is p["relay_2"].value is bool(bits & 16)
    assert p["compressor_running"].quality == "one_observed_stop"
    assert p["electric_heater_on"].value is (not p["relay_1"].value) is (not bool(bits & 8))
    assert p["electric_heater_on"].quality == "inferred_inverted"


@pytest.mark.parametrize("identity_only", (False, True))
def test_gt_cli(identity_only, capsys):
    args = ["eh203", "--model", "203gt", "/dev/fake"]
    if identity_only:
        args.append("--identity-only")
    with patch("sys.argv", args), patch.object(eh203.Client, "read", side_effect=DATA.__getitem__) as read:
        eh203.main()
    result = json.loads(capsys.readouterr().out)
    assert result["device"]["model"] == "EH-203T"
    if identity_only:
        read.assert_called_once_with(1)
        assert "points" not in result
    else:
        assert result["points"]["heater_hours"]["unit"] == "h"
        assert result["points"]["hot_gas"]["value"] == 95.1
