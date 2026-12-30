"""Read-only comparison of L1 valve readings with a simple PI model. No actuator I/O."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
from pathlib import Path
from statistics import mean
import time

from .device import device_info, open_service
from .project import Source, identity, write_json
from .views import write_views

TUNING = {56: "L1_SAATIMEN_P_ALUE", 57: "L1_SAATIMEN_I_AIKA", 58: "L1_SAATIMEN_D_AIKA"}
COLUMNS = ["seconds", "target_C", "supply_C", "calculated_percent", "position_percent"]


def tuning(source):
    rows = [r for r in source.rows if r.pid in TUNING]
    by_id = {r.pid: r for r in rows}
    if (len(rows) != len(TUNING) or {r.pid: r.name for r in rows} != TUNING
            or any(r.value is None or not r.low <= r.value <= r.high for r in rows)):
        raise ValueError("Check L1 tuning IDs and bounds")
    p, i, d = (by_id[k].value for k in TUNING)
    if not (2 <= p <= 600 and 5 <= i <= 300 and d == 0):
        raise ValueError("The PI comparison needs valid P and I values and D time zero")
    return p, i


def read_trace(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected PI trace column names")
        return [[float(value) for value in row] for row in reader]


def check_controller(source, device):
    if identity(device_info(device)) != source.device:
        raise ValueError("Unexpected controller")
    for row in source.rows:
        if row.pid in TUNING:
            prop = device.get_property(row.pid)
            if prop.get("id") != row.pid or prop.get("name") != row.name or prop.get("value") != row.value:
                raise ValueError("Tuning has changed. Take a new snapshot")


def observe(source, device, samples):
    """Sample the two valve percentages as separate values. No changes or mode requests."""
    if not 2 <= samples <= 181:
        raise ValueError("Use 2 to 181 samples at ten-second intervals")
    tuning(source)
    check_controller(source, device)
    rows = []
    first = time.monotonic()
    for _ in range(samples):
        if rows:
            time.sleep(max(0, first + len(rows) * 10 - time.monotonic()))
        t = time.monotonic()
        values = device.measurements()
        if len(values) != 28 or [values[j][1].lower() for j in (0, 8, 14, 15)] != ["c", "c", "%", "%"]:
            raise ValueError("Incomplete or unexpected measurement map")
        if not rows:
            first = t
        row = [round(t - first, 3)] + [values[j][0] for j in (0, 8, 14, 15)]
        print(json.dumps(dict(zip(COLUMNS, row)), allow_nan=False), flush=True)
        rows.append(row)
    check_controller(source, device)
    return rows


def replay_pi(source, rows):
    """Independent trapezoidal PI estimate initialized from the first reported position.
    Estimates stay unclipped so excursions outside 0..100 remain visible.
    """
    p, i = tuning(source)
    if not 2 <= len(rows) <= 10000:
        raise ValueError("Expected 2 to 10000 samples")
    series, area = [], 0.0
    for row in rows:
        if len(row) != 5 or not all(math.isfinite(x) for x in row):
            raise ValueError("Expected five finite numbers per sample")
        t, target, water, calculated, position = row
        if not (-50 <= target <= 150 and -50 <= water <= 150
                and 0 <= calculated <= 100 and 0 <= position <= 100):
            raise ValueError("Missing or out-of-range reading")
        error = target - water
        if not series:
            if t != 0:
                raise ValueError("Start the series at zero seconds")
            initial = error
        else:
            prev = series[-1]
            dt = t - prev[0]
            if not 0 < dt <= 60:
                raise ValueError("Expected increasing timestamps no more than 60 seconds apart")
            area += dt * (prev[1] - prev[2] + error) / 2
        model = rows[0][4] + (100.0 / p) * (error - initial + area / i)
        series.append([*row, round(model, 5)])
    differences = [abs(r[5]-r[4]) for r in series[1:]]
    return series, {"p_band_C": p, "i_time_s": i, "count": len(series), "seconds": series[-1][0],
                    "position_mae_pp": round(mean(differences), 4), "max_error_pp": round(max(differences), 4),
                    "outside_range": sum(not 0 <= r[5] <= 100 for r in series)}


def pi_header(p, i):
    return f"""/* Offline estimate of relative PI motion for the recorded P and I settings.
 * Supply error = target - measured temperature in degrees Celsius.
 * Start with the first recorded position. Use one step per interval.
 * No clipping, saturation handling, I/O or safety controller.
 */
#ifndef OPEN_HVAC_EH800_PI_H
#define OPEN_HVAC_EH800_PI_H
static inline double l1_pi_estimate(double previous_percent, double error_before,
                                    double error_after, double seconds) {{
    return previous_percent + (100.0 / {p}) *
        (error_after - error_before + seconds * (error_before + error_after) / (2.0 * {i}));
}}
#endif
"""


def export_pi(source, rows, out):
    series, summary = replay_pi(source, rows)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, headings, data in [("samples.csv", COLUMNS, rows),
                                 ("comparison.csv", COLUMNS + ["model_percent"], series)]:
        with (out / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headings)
            writer.writerows(data)
    write_json(out / "pi.json", summary)
    (out / "eh800_pi.h").write_text(pi_header(summary["p_band_C"], summary["i_time_s"]), "ascii")
    write_views("pi.html", out, "Vertailu.html", "Valve.html", [summary, series])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="Local EH-800B snapshot folder with original P/I/D settings")
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--csv", type=Path, help="Replay a saved samples.csv offline")
    choice.add_argument("--port", help="Read L1 measurements via the selected service port")
    parser.add_argument("--samples", type=int, help="Required with --port. One sample every ten seconds")
    parser.add_argument("--out", required=True, type=Path, help="New folder for samples, comparison, C99 and chart")
    args = parser.parse_args()
    if (args.port is None) != (args.samples is None):
        parser.error("Use --port and --samples together")
    os.umask(0o077)
    try:
        if args.out.exists():
            raise ValueError("Select an unused output path")
        src = Source.load(args.source)
        if args.port is None:
            rows = read_trace(args.csv)
        else:
            _, device = open_service(args.port)
            rows = observe(src, device, args.samples)
        print(json.dumps(export_pi(src, rows, args.out), indent=2))
    except (ValueError, OSError, RuntimeError, ImportError, csv.Error) as exc:
        raise SystemExit(f"EH-800B: {exc}") from exc


if __name__ == "__main__":
    main()
