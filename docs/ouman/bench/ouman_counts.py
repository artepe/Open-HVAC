"""Count Ouman export records locally without emitting labels or readings."""

import argparse
import csv
import json
import re
from collections import Counter


def eh800b(stream):
    ids = []
    bounded = 0
    fields = set()
    for line in stream:
        line = line.strip()
        if line.startswith("["):
            match = re.fullmatch(r"\[.+\]\s*//\s*(\d+)", line)
            if not match:
                raise ValueError("Malformed section")
            ids.append(int(match[1]))
            fields = set()
        elif ids and "=" in line:
            key, value = line.split("=", 1)
            if key in ("min_value", "max_value") and re.fullmatch(r"-?\d+", value):
                if key not in fields and fields:
                    bounded += 1
                fields.add(key)
    if not ids:
        raise ValueError("Missing sections")
    return dict(sections=len(ids), distinct_ids=len(set(ids)), numeric_bound_pairs=bounded)


def ouflex(stream):
    rows = csv.DictReader(stream)
    required = {"object", "property", "kind"}
    if not required.issubset(rows.fieldnames or []):
        raise ValueError("Missing columns")
    objects, properties, kinds = set(), set(), Counter()
    for row in rows:
        if None in row or None in row.values() or not row["kind"].strip():
            raise ValueError("Incomplete record")
        obj, prop = int(row["object"]), int(row["property"])
        objects.add(obj)
        properties.add((obj, prop))
        kind = row["kind"]
        kinds[kind if kind in ("empty", "error", "unavailable") else "other"] += 1
    return dict(objects=len(objects), pairs=len(properties), rows=sum(kinds.values()),
                outcomes=dict(kinds))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=["eh800b", "ouflex"])
    parser.add_argument("file")
    args = parser.parse_args()
    reader = eh800b if args.model == "eh800b" else ouflex
    try:
        encoding = "latin-1" if args.model == "eh800b" else "utf-8-sig"
        with open(args.file, encoding=encoding, newline="") as stream:
            print(json.dumps(reader(stream), indent=2, sort_keys=True))
    except (OSError, ValueError, csv.Error):
        parser.error("Cannot read export. Check model, format and encoding.")
