"""Cross-check published aggregate results, without a serial port or raw frames."""

import csv
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

from ouman_native.protocol import write_request


ROOT = Path(__file__).parents[1] / "docs" / "ouman" / "eh203"


def test_write_coverage_216():
    with (ROOT / "fields.csv").open(encoding="utf-8", newline="") as src:
        fields = list(csv.DictReader(src))
    with (ROOT / "2.16/write-coverage-20261227.csv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    assert len(rows) == len(fields) == len({row["key"] for row in rows}) == 88
    assert Counter(row["prior"] for row in rows) == {"single": 39, "group": 7, "none": 42}
    assert Counter(row["prior"] for row in rows if row["panel"] == "1") == {
        "single": 18, "group": 2, "none": 1,
    }
    for field, row in zip(fields, rows):
        assert all(field[name] == row[name] for name in ("id", "offset", "key"))
        assert row["panel"] in {"0", "1"}
        if row["prior"] == "single":
            assert not any(row[k] for k in (
                "trial_27", "changed_offset", "test_hex", "restore_hex", "request_gap_s"
            ))
            continue
        assert row["trial_27"] == "restored"
        width = 2 if field["type"] == "u16" else 1
        assert 0 <= int(row["changed_offset"]) - int(field["offset"]) < width
        assert Decimal(row["request_gap_s"]) > 0
        assert len(bytes.fromhex(row["test_hex"])) == len(bytes.fromhex(row["restore_hex"])) == 1
        assert row["test_hex"] != row["restore_hex"]


def test_linked_bytes_216():
    with (ROOT / "fields.csv").open(encoding="utf-8", newline="") as src:
        fields = {row["key"]: row for row in csv.DictReader(src)}
    with (ROOT / "2.16/write-coverage-20261227.csv").open(encoding="utf-8", newline="") as src:
        coverage = {row["key"]: row for row in csv.DictReader(src)}
    with (ROOT / "2.16/linked-bytes.csv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    mapped = {(int(row["id"]), int(row["offset"])) for row in fields.values()}
    places = set()
    for row in rows:
        field = fields[row["key"]]
        assert (row["id"], row["offset"]) == (field["id"], field["offset"])
        here = int(row["id"]), int(row["offset"])
        other = int(row["other_id"]), int(row["other_offset"])
        # The second copy is another address for the field, not a field of its own.
        assert other not in mapped
        assert 0 <= other[1] < 31
        assert {here[0], other[0]} in ({12, 14}, {12, 65}, {14, 66})
        places |= {here, other}
        assert row["other_to_field"] == "2026-12-27"
        if row["field_to_other"] == "2026-12-27":
            assert coverage[row["key"]]["trial_27"] == "restored"
    assert len(rows) == 11
    assert len(places) == 22
    assert Counter(row["field_to_other"] for row in rows) == {
        "2026-12-18": 6, "2026-12-27": 4, "": 1,
    }


def test_relay_slots_216():
    """Sixteen slots and one shared value give every published reading."""
    def places(block):
        """Where each field of a block is kept, its first byte and its size."""
        def cell(column, slot):
            if slot >= 10:
                return "shared"
            if block in (10, 11):
                slot = slot + 10 if slot < 6 else slot - 6
            return column, slot

        if block in (8, 10):
            return [(cell("minute", k), 1 + 2 * k, 2) for k in range(14)]
        return ([(cell("days", k), k, 1) for k in range(14)]
                + [(cell("type", k), 14 + k, 1) for k in range(16)])

    with (ROOT / "2.16/relay-slots-20261227.csv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    writes = Counter((row["test"], row["written_id"], row["sent_hex"]) for row in rows)
    assert {test: count for (test, _, _), count in writes.items()} == dict.fromkeys((
        "fourteen_times", "ten_times", "ten_types", "one_weekday",
        "second_block_1_6", "second_block_7_10", "second_events_1_6", "second_events_7_10",
    ), 4)
    assert [row["read_id"] for row in rows] == ["8", "9", "10", "11"] * 8
    for row in rows:
        sent, table = bytes.fromhex(row["sent_hex"]), {}
        for place, at, size in places(int(row["written_id"])):
            table[place] = int.from_bytes(sent[at:at + size], "big")
        block = bytearray(31)
        for place, at, size in places(int(row["read_id"])):
            block[at:at + size] = (table.get(place, 0) % 256 ** size).to_bytes(size, "big")
        assert block.hex() == row["read_hex"], (row["test"], row["read_id"])


def test_serial_temperature_frames_216():
    """The two example frames can be sent as they are printed: whole, with the right checksum."""
    text = (ROOT / "2.16/bus-measurements-20261227.md").read_text(encoding="utf-8")
    value, route = (bytes.fromhex(line) for line in re.findall(r"^02 82 [0-9A-F ]+$", text, re.M))
    assert value == write_request(19, (-1000).to_bytes(2, "big", signed=True))
    routing = route[5:-1]
    assert route == write_request(17, routing) and len(routing) == 31
    # Only the outdoor temperature comes from the serial line. For a DHW measurement it is dangerous.
    assert [offset for offset, source in enumerate(routing) if source == 0x0B] == [1]
