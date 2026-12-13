"""Summarize a nine-column Ouflex connection export without printing labels."""

import argparse
import csv
import json


def summarize(stream):
    rows = csv.reader(stream)
    if len(next(rows, [])) != 9:
        raise ValueError("Expected a nine-column header")
    applications, blocks, references = set(), set(), set()
    count = unnamed = 0
    for row in rows:
        if not row:
            continue
        if len(row) != 9 or not row[0].strip() or not row[2].strip():
            raise ValueError(f"Invalid connection at line {rows.line_num}")
        if not all(value.isdecimal() for value in row[5:8]):
            raise ValueError(f"Invalid reference at line {rows.line_num}")
        applications.add(row[0])
        blocks.add((row[0], row[2]))
        references.add(tuple(map(int, row[5:8])))
        count += 1
        unnamed += int(not row[8].strip())
    return {
        "applications": len(applications),
        "blocks": len(blocks),
        "connections": count,
        "distinct_references": len(references),
        "unnamed_connections": unnamed,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export")
    args = parser.parse_args()
    try:
        with open(args.export, encoding="utf-8-sig", newline="") as stream:
            print(json.dumps(summarize(stream), indent=2))
    except (OSError, UnicodeError, csv.Error):
        parser.error("Cannot read the export as UTF-8 CSV")
    except ValueError as error:
        parser.error(str(error))
