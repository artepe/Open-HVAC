"""Cross-check published aggregate results, without a serial port or raw frames."""

import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path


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
