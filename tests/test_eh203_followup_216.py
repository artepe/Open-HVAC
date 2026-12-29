"""Reproduce the 29 December 2.16 follow-up from the public tables."""

import csv
from collections import Counter, defaultdict
from itertools import combinations, groupby, pairwise
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[1] / "docs" / "ouman" / "eh203" / "2.16"


def table(name):
    with (ROOT / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_survey_coverage_and_withheld_counts():
    ids = table("ids-20261229.csv")
    assert [int(r["id"]) for r in ids] == list(range(256))
    assert Counter(r["result"] for r in ids) == {
        "read": 66,
        "prior": 6,
        "rejected": 184,
    }
    assert sum(int(r["requests_20261229"]) for r in ids) == 701
    accepted = [r for r in ids if r["result"] != "rejected"]
    assert Counter(r["role_confidence"] for r in accepted) == {
        "identified": 26,
        "partial": 39,
        "unknown": 7,
    }
    positions = table("bytes-20261229.csv")
    assert [(r["id"], int(r["offset"])) for r in positions] == [
        (r["id"], offset) for r in accepted for offset in range(int(r["payload_bytes"]))
    ]
    assert len(positions) == 1282
    hidden = [r for r in positions if r["variation"] == "withheld"]
    assert len(hidden) == 414
    for r in hidden:
        assert r["evidence"] == "withheld"
        assert not any(v for k, v in r.items() if k.startswith(("reads_", "distinct_")))


def test_followup_read_scope():
    counts = {int(r["id"]): r for r in table("followup-reads-20261229.csv")}
    assert len(counts) == 48
    assert not counts.keys() & {46, 95, 96, 97, 98, 99}
    phases = ["mixed_series", "short_checks", "extended_l2"]
    assert [sum(int(r[p]) for r in counts.values()) for p in phases] == [352, 163, 57]
    assert [int(counts[15][p]) for p in phases] == [36, 14, 39]
    for block in (2, 3, 36, 38):
        assert [int(counts[block][p]) for p in phases] == [48, 24, 0]

    survey = {int(r["id"]): r for r in table("ids-20261229.csv")}
    assert all(survey[i]["result"] == "read" for i in counts)
    unknown = table("unknown-blocks-20261229.csv")
    assert {int(r["id"]) for r in unknown} == {
        i for i, r in survey.items() if r["role_confidence"] == "unknown"
    }
    for r in unknown:
        i = int(r["id"])
        assert r["payload_bytes"] == survey[i]["payload_bytes"]
        assert r["v216_recheck"] == counts[i]["mixed_series"] == "4"
        assert r["pattern"] == ("00ff" if i == 53 else "all_zero")
        assert int(r["total"]) == sum(
            int(r[k]) for k in ("v215", "v216_earlier", "v218", "v216_recheck")
        )
    assert sum(int(r["total"]) for r in unknown) == 480


def test_native_offsets_match_known_fields():
    fields = {
        (r["id"], r["key"]): int(r["offset"]) for r in table("fields-observed.csv")
    }
    layout = {
        "12": (128, 0, "LSB"),
        "14": (157, 0, "LSB"),
        "44": (198, 1, "MSB"),
        "47": (281, 0, "LSB"),
    }
    rows = table("register-offsets-20261229.csv")
    assert len({(r["id"], r["field"]) for r in rows}) == len(rows) == 48
    for r in rows:
        first_register, start, first_half = layout[r["id"]]
        assert r["first_byte"] in {"LSB", "MSB"}
        offset = (
            start
            + 2 * (int(r["register"]) - first_register)
            + (r["first_byte"] != first_half)
        )
        assert offset == int(r["offset"]) == fields[r["id"], r["field"]]


def test_clock_status_is_not_specific_to_the_read_id():
    rows = table("clock-status-20261229.csv")
    assert Counter((r["write_id"], r["next_id"]) for r in rows) == {
        ("2", "2"): 22,
        ("2", "1"): 1,
        ("40", "40"): 10,
    }
    for r in rows:
        assert int(r["ack_status_hex"], 16) >> 3 & 7 == 0
        assert int(r["next_status_hex"], 16) >> 3 & 7 == 5
    assert Counter(r["second_status_hex"] for r in rows) == {"06": 32, "2E": 1}


def test_clock_order_and_rate():
    rows = table("clock-samples-20261229.csv")
    assert len(rows) == 288
    assert all(int(a["elapsed_ms"]) < int(b["elapsed_ms"]) for a, b in pairwise(rows))
    expected = {
        # ID: backwards seconds, host gap (ms), reversed pairs, ties, longest tie (ms), slope
        2: (2, 639, 8, 17, 3839, 1.04990),
        3: (3, 644, 11, 15, 3839, 1.05762),
        36: (1, 669, 4, 17, 3994, 1.04991),
        38: (2, 667, 4, 14, 3323, 1.05291),
    }
    decreases = 0
    retained = 0
    for block, result in expected.items():
        samples = [r for r in rows if int(r["id"]) == block]
        assert Counter(r["series"] for r in samples) == {"mixed": 48, "single": 24}
        points = [
            (int(r["elapsed_ms"]), 60 * int(r["minute"]) + int(r["second"]))
            for r in samples
        ]
        decreases += sum(a > b for (_, a), (_, b) in pairwise(points))
        single = points[48:]
        jumps = [(a - b, y - x) for (x, a), (y, b) in pairwise(single) if a > b]
        assert jumps == [result[:2]]
        reversed_pairs = sum(a > b for (_, a), (_, b) in combinations(single, 2))
        ties = [y - x for (x, a), (y, b) in combinations(single, 2) if a == b]
        assert (reversed_pairs, len(ties), max(ties)) == result[2:5]

        minutes = defaultdict(list)
        for t, sec in points[:48]:
            if 5 <= sec % 60 <= 55:
                minutes[sec // 60].append((t / 1000, sec))
        xx = xy = 0
        for group in minutes.values():
            if len(group) < 8:
                continue
            retained += len(group)
            mx, my = map(mean, zip(*group))
            xx += sum((x - mx) ** 2 for x, _ in group)
            xy += sum((x - mx) * (y - my) for x, y in group)
        assert round(xy / xx, 5) == result[-1]
    assert (decreases, retained) == (7, 117)


def test_pump_transition_bounds():
    rows = table("pump-windows-20261229.csv")
    assert sum(int(r["reads"]) for r in rows) == 2071
    assert len({r["trial"] for r in rows}) == 5
    changes = 0
    repeats = []
    for _, group in groupby(rows, key=lambda r: r["segment"]):
        segment = list(group)
        assert len({(r["trial"], r["limit_c"], r["delay_h"]) for r in segment}) == 1
        transitions = []
        for a, b in pairwise(segment):
            assert int(a["last_reply_ms"]) < int(b["first_request_ms"])
            if a["stop_bit"] != b["stop_bit"]:
                # Bound the switch by the previous request and the first changed reply.
                transitions.append(
                    (b["stop_bit"], int(a["last_request_ms"]), int(b["first_reply_ms"]))
                )
        changes += len(transitions)
        for first, last in pairwise([t for t in transitions if t[0] == "0"]):
            repeats.append(
                (
                    segment[0]["limit_c"],
                    last[2] - first[2],
                    last[1] - first[2],
                    last[2] - first[1],
                )
            )
    assert changes == 17
    assert repeats == [("19", 11065, 10409, 11709), ("17", 10409, 5419, 15354)]


def test_room_inputs_and_targets():
    rows = table("room-samples-20261229.csv")
    assert [int(r["sample"]) for r in rows] == list(range(1, 216))
    by_phase = {
        name: list(group) for name, group in groupby(rows, key=lambda r: r["phase"])
    }
    assert {k: len(v) for k, v in by_phase.items()} == {
        "baseline": 3,
        "equal": 43,
        "swapped": 43,
        "restored": 37,
        "followup": 89,
    }
    errors = []
    for r in rows:
        for circuit, curve in (("l1", 65), ("l2", 42)):
            residual = (
                int(r[circuit + "_target_c"]) - curve - int(r[circuit + "_room_c"])
            )
            assert residual == int(r[circuit + "_residual_c"])
            if residual:
                errors.append((int(r["sample"]), circuit, residual))
    assert errors == [(n, "l2", 1) for n in range(175, 216)]
    assert int(rows[-1]["elapsed_ms"]) - int(rows[174]["elapsed_ms"]) == 191751
    assert all((r["l2_room_c"], r["l2_target_c"]) == ("-5", "38") for r in rows[174:])

    steps = table("room-steps-20261229.csv")
    assert len(steps) == 6
    for step in steps:
        circuit = step["circuit"].lower()
        assert step["id"] == {"l1": "22", "l2": "28"}[circuit]
        group = by_phase[step["phase"]]
        old, new = (int(step[k]) for k in ("last_old_ms", "first_new_ms"))
        assert int(step["ack_ms"]) < int(step["verified_ms"]) < old < new
        expected = 4 * (21.5 - float(step["after_c"])) + {"l1": -4, "l2": -2}[circuit]
        assert all(
            float(r[circuit + "_input_c"]) == float(step["after_c"]) for r in group
        )
        assert all(int(r[circuit + "_room_c"]) == expected for r in group[-8:])
        for suffix in ("_room_c", "_target_c"):
            key = circuit + suffix
            changes = [
                (int(a["elapsed_ms"]), int(b["elapsed_ms"]))
                for a, b in pairwise(group)
                if a[key] != b[key]
            ]
            assert changes == [(old, new)]
