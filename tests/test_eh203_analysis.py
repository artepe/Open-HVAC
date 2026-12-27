"""Check offline validation, decoding and comparison of the larger capture set."""
import json
from pathlib import Path

import pytest

from tools.eh203_analyze import IDS, compare, schedule, settings, size
from tools.eh203_capture import blocks
from ouman_native.protocol import ProtocolError


def sample():
    data = {k: bytes(size(k)) for k in IDS}
    data[1] = bytes(4) + b"203\0\xda" + bytes(22)
    return data


def test_differences_require_complete_same_identity():
    data = sample()
    assert len(IDS) == 71 and 46 not in IDS
    assert compare(data, {**data, 51: b"\x09"}) == {51: [0]}
    with pytest.raises(ProtocolError):
        compare(data, {**data, 1: b"\x01" + data[1][1:]})
    with pytest.raises(ProtocolError):
        compare(data, {**data, 99: bytes(181)})
    with pytest.raises(ProtocolError):
        compare(data, {k: v for k, v in data.items() if k != 13})


def test_field_scales_and_signed_values():
    data = sample()
    data[13] = b"\x00\x00\xd7" + bytes(28)
    data[44] = bytes(15) + b"\xf1" + bytes(15)
    values = {r["key"]: r["value"] for r in settings(data)}
    assert len(values) == 88
    assert values["l1_room_setpoint"] == "21.5"
    assert values["r1_outdoor_threshold"] == "-15"


def test_midnight_and_unknown_event():
    data = sample()
    data[5] = bytes([127, 1]) + bytes(12) + bytes([16, 99]) + bytes(15)
    first, second = schedule(data)
    assert first["time"] == "00:00" and len(first["days"]) == 7
    assert second["name"] is None


def test_relay_events_in_the_second_block():
    data = {k: bytearray(v) for k, v in sample().items()}

    def put(address, slot, minute, mask, code):
        data[address][1+2*slot:3+2*slot] = minute.to_bytes(2, "big")
        data[address+1][slot], data[address+1][14+slot] = mask, code

    put(8, 0, 480, 1, 0x13)
    put(8, 3, 960, 2, 0x23)
    put(10, 0, 600, 64, 0x14)
    # 2.16 returns the first four events of IDs 8 and 9 again in slots 7-10.
    put(10, 6, 480, 1, 0x13)
    put(10, 9, 960, 2, 0x23)
    seen = [(e["pair"], e["slot"], e["time"], e["days"], e["name"], e["action"]) for e in schedule(data)]
    assert seen == [([8, 9], 0, "08:00", ["Mon"], "Relay 1", "on"),
                    ([8, 9], 3, "16:00", ["Tue"], "Relay 1", "off"),
                    ([10, 11], 0, "10:00", ["Sun"], "Relay 2", "on")]
    # Another time, day or type in the same slot is an event of its own.
    for change in ((961, 2, 0x23), (960, 4, 0x23), (960, 2, 0x24)):
        put(10, 9, *change)
        assert len(list(schedule(data))) == 4
    del data[10], data[11]
    assert len(list(schedule(data))) == 2


def test_replay_fragmented_data_and_detect_corruption(tmp_path):
    p = tmp_path / "trace.jsonl"
    row = json.loads((Path(__file__).parent /
                      "fixtures/ouman_eh203/physical_218.json").read_text())["frames"][0]
    wire = bytes.fromhex(row["rx"])
    records = [("TX", row["tx"]), ("RX", wire[:7].hex()), ("RX", wire[7:].hex())]
    p.write_text("".join(json.dumps(dict(time="t", direction=d, hex=h))+"\n" for d, h in records))
    assert blocks(p)[1] == wire[5:-1]
    p.write_text(p.read_text().replace(wire[7:].hex(), wire[7:-1].hex()))
    with pytest.raises(ProtocolError):
        blocks(p)
