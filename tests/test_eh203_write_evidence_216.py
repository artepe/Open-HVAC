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
