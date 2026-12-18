"""Synthetic event hypotheses and the published redacted 2.18 replay only."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from ouman_native import eh203
from ouman_native.eh203_alarms import MEASUREMENTS, message_hint, record46
from ouman_native.protocol import ProtocolError, checksum, read_request
from tools.eh203_capture import IDS
from tools.eh203_panel.display import ALLOWED
from test_ouman_native import Port


def frame(data, hh=2, address=46):
    body = bytes([hh, len(data) + 2, 0, address]) + data
    return bytes([2]) + body + bytes([checksum(body)])


def test_predicate():
    assert [s for s in range(0, 128, 2) if message_hint(s)] == [0x20, 0x22, 0x24, 0x26,
                                                                 0x60, 0x62, 0x64, 0x66]
    for hh in (0x02, 0x06, 0x2e):
        assert not message_hint(hh)
    for hh in (5, 0x81, 0x82, 0x120, -1):
        with pytest.raises(ProtocolError):
            message_hint(hh)


@pytest.fixture
def synthetic():
    data = bytearray(29)
    data[2] = 9
    data[3:5] = (-125).to_bytes(2, "big", signed=True)
    data[16:23] = bytes([7, 234, 12, 18, 11, 10, 9])
    data[27:] = bytes.fromhex("865a")
    return bytes(data)


def test_candidates(synthetic):
    result = record46(frame(synthetic, 0x22))
    assert result.message_hint and result.clock_candidate == "2026-12-18T11:10:09"
    assert result.index_candidates == ((2, 9),)
    assert MEASUREMENTS[8] == 33
    words = {w.offset: w for w in result.word_candidates}
    assert (words[3].signed, words[3].tenths, words[3].hundredths) == (-125, -12.5, -1.25)
    assert words[27].marker and words[27].hundredths is None and words[27].tenths is None
    assert not set(range(15, 23)).intersection(words)
    assert words[0].hundredths == 0


def test_no_fabricated_date_or_source():
    data = bytearray(29)
    data[16:23] = bytes([7, 208, 140, 120, 141, 125, 31])
    result = record46(frame(bytes(data)))
    assert result.index_candidates == () and result.clock_candidate is None


def test_reject_invalid(synthetic):
    good = frame(synthetic)
    for bad in (frame(synthetic, address=45), frame(synthetic, 5), frame(synthetic, 0x82),
                frame(synthetic[:-1]), good[:-1] + bytes([good[-1] ^ 1]), good + b"x"):
        with pytest.raises(ProtocolError):
            record46(bad)


@pytest.mark.parametrize("match", [True, False])
def test_sample_has_no_extra_requests(match):
    path = Path(__file__).parent / "fixtures/ouman_eh203/physical_218.json"
    replies = {r["id"]: bytes.fromhex(r["rx"]) for r in json.loads(path.read_text())["frames"]}
    if not match:
        replies[18] = frame(replies[18][5:-1], 0x2e, 18)
    port = Port(lambda req: replies[req[4]])
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.usb_serial"), \
            patch("ouman_native.serial_client.sleep"):
        points = eh203.snapshot("/dev/fake")
    assert points["message_hint"].value is match
    assert points["l2_supply_fault"].value is True
    assert all(46 not in ids for ids in (IDS, ALLOWED, eh203.SIZES))
    assert port.writes == [read_request(k) for k in eh203.SIZES]


def test_status_counts_match_public_bench_totals():
    import csv

    root = Path(__file__).parents[1] / "docs/ouman/eh203"

    def table(name):
        with (root / name).open(encoding="utf-8") as source:
            return list(csv.DictReader(source))

    rows = table("status-counts.csv")
    counts = {(int(row["request_id"]), row["command_hex"]):
              tuple(int(row["hh_" + col]) for col in ("02", "05", "06", "2e"))
              for row in rows}
    assert len(rows) == len(counts)
    assert sum(map(sum, counts.values())) == 4453
    assert counts.pop((46, "81")) == (3, 0, 0, 0)
    for block in table("2.16/blocks.csv"):
        key = int(block["id"])
        assert sum(counts.pop((key, "81"))) == int(block["reads"])
        assert counts.pop((key, "82"), (0, 0, 0, 0)) == (
            0, int(block["writes_rejected"]), int(block["writes_accepted"]), 0)
    assert not counts
