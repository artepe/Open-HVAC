"""Synthetic EWYE-CZ scans and CSV writer, usable without a transport."""
import csv

from .profile import ALARMS, BLOCKS, PUMP_BLOCKS, active_alarms, readings


def demo():
    """Synthetic changes, including two alarms seen in the same scan."""
    words = {addr: 0 for start, count in BLOCKS + PUMP_BLOCKS for addr in range(start, start + count)}
    words.update({11: 3, 12: 425, 13: 560, 14: 1000, 15: 3, 16: 382, 17: 420,
                  24: 65536 - 38, 101: 1, 153: 71, 157: 39, 300: 2, 400: 2,
                  321: 1, 421: 1, 325: 540, 425: 580, 326: 500, 426: 520})
    for second, changes in enumerate(({}, {62: 1}, {398: 256, 498: 256},
                                      {398: 0, 498: 0, 62: 0}, {299: 2048, 157: 0})):
        stamp = f"2026-01-01T00:00:{second * 5:02d}+00:00"
        words.update(changes)
        yield stamp, stamp, words.copy()


def record(samples, output, source, *, verbose=True):
    """Compare only complete scans. An existing alarm at startup has an unknown start time."""
    previous = writer = None
    for start, end, words in samples:
        active = active_alarms(words)
        baseline = previous is None
        row = dict(source=source, start_utc=start, end_utc=end, **readings(words),
                   baseline=int(baseline), active=" | ".join(sorted(active)),
                   appeared="" if baseline else " | ".join(sorted(active - previous)),
                   cleared="" if baseline else " | ".join(sorted(previous - active)))
        row.update({f"raw_{address}": words[address] for address in sorted(ALARMS)})
        if output is not None:
            if writer is None:
                writer = csv.DictWriter(output, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            output.flush()
        previous = active
        if not verbose:
            continue
        pump = (f"  pump {row['pump_pct']}%  dP {row['unit_dp_kPa']} kPa"
                if "pump_pct" in row else "")
        print(f"{start}  {source}  status {row['status']}  in {row['inlet_C']:.1f} C  "
              f"out {row['outlet_C']:.1f} C  defrost {row['defrost']}  "
              f"pump request {row['pump_request']}{pump}  "
              f"C1 {row['c1_capacity_pct']:.1f}%  C2 {row['c2_capacity_pct']:.1f}%", flush=True)
        if baseline:
            print("  Initially active:", row["active"] or "none", flush=True)
        for key in ("appeared", "cleared"):
            if row[key]:
                print(f"  {key.capitalize()}: {row[key]}", flush=True)
