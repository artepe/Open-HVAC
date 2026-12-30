"""Model only the base five-point curve. All temperatures in the project use tenths of °C."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from statistics import mean

from .formats import compare_otr, pack_week, records, trend, unpack_week
from .reference import c_header
from .views import write_views

Y = (67, 69, 71, 73, 75)
X = tuple(p + 1 for p in Y)
EXPECTED = {54: "L1_SAATIMEN_MENOVEDEN_MINIMI", 55: "L1_SAATIMEN_MENOVEDEN_MAKSIMI",
            60: "L1_SAATIMEN_KAYRAN_TYYPPI"}
for i, letter in enumerate("ABCDE"):
    EXPECTED[Y[i]] = f"L1_KAYRAN_MENOVESI_5{letter}"
    EXPECTED[X[i]] = f"L1_KAYRAN_ULKOLAMPO_5{letter}"
FORMAT = "open-hvac/eh800b-3.1.3/l1-v1"


def identity(info: str) -> str:
    lines = [s.strip() for s in info.splitlines()]
    devices = [line for line in lines if line.startswith("Device:")]
    serials = [s.partition(":")[2].strip() for s in lines if s.startswith("Serial Number:")]
    if (len(devices) != 1 or not re.fullmatch(r"Device:\s*OUMAN EH-800B\s+V3\.1\.3", devices[0])
            or not serials or not all(serials)):
        raise ValueError("Expected an identified OUMAN EH-800B V3.1.3")
    return hashlib.sha256("\n".join(serials).encode()).hexdigest()


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


@dataclass
class Source:
    device: str
    rows: list
    week: bytes
    samples: list
    comparison: dict | None

    @classmethod
    def load(cls, folder: Path) -> Source:
        key = identity((folder / "DEVINFO.txt").read_text("latin1"))
        rows = records((folder / "objects.dat").read_bytes(), (folder / "objects.ini").read_bytes())
        week = (folder / "L1_week.tpg").read_bytes()
        samples = trend((folder / "trend.log").read_bytes())
        otr = folder / "trend.otr"
        check = compare_otr(samples, otr.read_bytes()) if otr.exists() else None
        return cls(key, rows, week, samples, check)

    def profile(self) -> dict:
        points = {r.pid: r for r in self.rows if r.pid in EXPECTED}
        if (len(points) != len(EXPECTED) or sum(r.pid in EXPECTED for r in self.rows) != len(points)
                or any(p.name != EXPECTED[k] or p.value is None or not p.low <= p.value <= p.high
                       for k, p in points.items())):
            raise ValueError("Missing, ambiguous or inconsistent L1 settings")
        if points[60].value != 1:
            raise ValueError("Only the observed five-point L1 profile is supported")
        xs = [points[k].value for k in X]
        limits = [points[k].value for k in (54, 55)]
        if (sorted(set(xs)) != xs or xs[0] < -500 or xs[-1] > 500
                or not all(0 <= points[k].value <= 1000 for k in Y)
                or not 50 <= limits[0] < limits[1] <= 950):
            raise ValueError("Check curve coordinates and supply limits")
        profile = {"format": FORMAT, "outdoor_dC": xs, "limits_dC": limits,
                   "supply_dC": [points[k].value for k in Y], "week": unpack_week(self.week)}
        # A local mix-up check, not an authorization or authentication mechanism.
        profile["source"] = hashlib.sha256((self.device + json.dumps(profile, sort_keys=True)).encode()).hexdigest()
        return profile

    def build(self, project: dict) -> tuple[bytes, list]:
        original = self.profile()
        if type(project) is not dict or set(project) != set(original):
            raise ValueError("Unexpected project fields")
        for key in ("format", "source", "outdoor_dC", "limits_dC"):
            if json.dumps(project[key]) != json.dumps(original[key]):
                raise ValueError(f"Changed profile field: {key}")
        ys = project["supply_dC"]
        if type(ys) is not list or len(ys) != 5 or any(type(y) is not int for y in ys):
            raise ValueError("Expected five integer supply temperatures in tenths of a degree")
        week = pack_week(project["week"])
        low, high = original["limits_dC"]
        if ys != original["supply_dC"] and (sorted(ys, reverse=True) != ys or
                                            not all(low <= y <= high for y in ys)):
            raise ValueError("Keep the curve non-increasing and within the original L1 limits")
        changes = []
        for pid, val in zip(Y, ys):
            row = next(r for r in self.rows if r.pid == pid)
            if val != row.value:
                if not max(0, row.low) <= val <= min(1000, row.high) or val % 10:
                    raise ValueError("Use whole °C within the exported point limits")
                changes.append({"id": pid, "expected": row.value, "requested": val})
        return week, changes


def target(project: dict, outside: int) -> float | None:
    """Linear interpolation between known breakpoints only, returned in tenths."""
    xs, ys = project["outdoor_dC"], project["supply_dC"]
    low, high = project["limits_dC"]
    for i, (a, b) in enumerate(zip(xs, xs[1:])):
        if a <= outside <= b:
            y = ys[i] + (outside - a) * (ys[i+1] - ys[i]) / (b - a)
            return max(low, min(high, y))
    return None


def replay(project: dict, samples: list) -> list:
    result = []
    for at, row in samples:
        x, supply, valve, demand = row[0], row[1], row[6], row[8]
        y = target(project, x)
        if y is None or demand == -9999:
            continue
        result.append([at.isoformat(), x / 10, None if supply == -9999 else supply / 10,
                       None if valve == -9999 else valve, demand / 10, round(y / 10, 4)])
    return result


def compare(rows: list) -> dict:
    errors = [abs(r[4] - r[5]) for r in rows]
    if not errors:
        return {"count": 0}
    return {"count": len(rows), "first": rows[0][0], "last": rows[-1][0],
            "mae_C": round(mean(errors), 4), "max_error_C": round(max(errors), 4),
            "within_0.2_C": sum(e <= .2000001 for e in errors)}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", "utf-8")


def export(source: Source, out: Path, project: dict) -> dict:
    """Make a new private work folder. Never replace the source or an earlier build."""
    week, changes = source.build(project)
    baseline = source.profile()
    base_rows = replay(baseline, source.samples)
    rows = replay(project, source.samples)
    if not rows:
        raise ValueError("No matching trend data in the interval between outer points")
    # Predict the on-disk value bytes for comparison to a later capture.
    # This never edits the settings file or exports the opaque text areas.
    expected_words = []
    for change in changes:
        record = next(r for r in source.rows if r.pid == change["id"])
        expected_words.append({"id": record.pid, "offset": record.offset + 4,
                               "before_le": record.value.to_bytes(2, "little").hex(),
                               "after_le": change["requested"].to_bytes(2, "little").hex()})
    summary = {"records": len(source.rows), "numeric": sum(r.value is not None for r in source.rows),
               "unique_ids": len(set(r.pid for r in source.rows)), "samples": len(source.samples),
               "otr": source.comparison, "events": len(project["week"]),
               "week_changed_offline_only": week != source.week, "changes": changes,
               "predicted_dat_words": expected_words,
               "baseline_all": compare(base_rows), "baseline_last_144": compare(base_rows[-144:]),
               "project_all": compare(rows), "project_last_144": compare(rows[-144:])}
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    write_json(out / "project.json", project)
    write_json(out / "report.json", summary)
    (out / "L1_week.tpg").write_bytes(week)
    (out / "eh800_l1.h").write_text(c_header(project), "ascii")
    # Omit values and text bodies from the structure map.
    write_json(out / "layout.json", [
        {"offset": r.offset, "id": r.pid, "tag": hex(r.tag), "bytes": 70 if r.value is None else 10,
         "name": r.name} for r in source.rows])
    with (out / "replay.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["wall_time", "outdoor_C", "supply_C", "valve_percent", "target_C", "model_C"])
        writer.writerows(rows)
    bundle = {"base": baseline, "project": project, "rows": [r[:5] for r in rows]}
    write_views("editor.html", out, "EH-800B.html", "EH-800B.en.html", bundle)
    return summary
