#!/usr/bin/env python3
"""Change one allowlisted F1355 setting through a NibeGW gateway, with preview, checks and readback.

Default is a read-only preview. A write needs --apply and typing APPLY.
Exit codes: 0 ok/preview, 2 refused by a check, 3 uncertain (no answer: inspect the display), 4 denied by the pump,
5 readback mismatch.
"""
import argparse
import ipaddress
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from nibegw import Denied, NibeGW, Uncertain

ALLOWLIST = json.loads(Path(__file__).with_name("writable.json").read_text(encoding="utf-8"))["registers"]


class Refused(Exception):
    pass


def to_raw(point, value):
    raw = round(value * point["factor"])
    if abs(raw / point["factor"] - value) > 1e-9:
        raise Refused(f"{value} is not a multiple of 1/{point['factor']}")
    return raw


def show(point, raw):
    return f"{raw / point['factor']:g}{(' ' + point['unit']) if point['unit'] else ''} (raw {raw})"


def check(point, current, new, site_min=None, site_max=None):
    """Return a list of reasons the change is refused (empty = allowed)."""
    reasons = []
    if "allowed_raw" in point:
        if new not in point["allowed_raw"]:
            reasons.append(f"raw {new} not in allowed values {point['allowed_raw']}")
    else:
        if not point["raw_min"] <= new <= point["raw_max"]:
            reasons.append(f"raw {new} outside manufacturer range {point['raw_min']}..{point['raw_max']}")
        if abs(new - current) > point["max_step_raw"]:
            reasons.append(f"change {abs(new - current)} raw exceeds max step {point['max_step_raw']}")
        if site_min is not None and new < to_raw(point, site_min):
            reasons.append(f"below site minimum {site_min}")
        if site_max is not None and new > to_raw(point, site_max):
            reasons.append(f"above site maximum {site_max}")
    if new == current:
        reasons.append("new value equals current value")
    return reasons


def run(args, client, confirm=input, out=print):
    register = str(args.register)
    if register not in ALLOWLIST:
        raise Refused(f"register {register} is not in writable.json")
    point = ALLOWLIST[register]
    size = point["size"]
    audit = open(args.audit, "a", encoding="utf-8") if args.audit else None

    def log(stage, **fields):
        if audit:
            audit.write(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(), register=int(register),
                                        stage=stage, **fields)) + "\n")
            audit.flush()

    expect, new = to_raw(point, args.expect), to_raw(point, args.value)
    current = client.read(int(register), size)
    log("read", raw=current)
    out(f"{register} {point['title']}: current {show(point, current)}, proposed {show(point, new)}")
    if current != expect:
        raise Refused(f"current value {show(point, current)} differs from --expect {show(point, expect)}")
    reasons = check(point, current, new, args.site_min, args.site_max)
    if reasons:
        raise Refused("; ".join(reasons))
    if not args.apply:
        out("Preview only: nothing written. Add --apply to write.")
        return 0
    if confirm("Type APPLY to write this value: ").strip() != "APPLY":
        raise Refused("not confirmed")
    again = client.read(int(register), size)
    if again != current:
        raise Refused(f"value changed to {show(point, again)} while waiting for confirmation")
    log("write", before=current, after=new)
    client.write(int(register), new, size)
    time.sleep(args.settle)
    readback = client.read(int(register), size)
    log("readback", raw=readback)
    if readback != new:
        out(f"READBACK MISMATCH: {show(point, readback)}. Check the display; restore with --expect {readback / point['factor']:g}.")
        return 5
    out(f"Written and verified: {show(point, readback)}. Undo: --expect {args.value:g} --value {args.expect:g}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gateway", required=True, help="NibeGW IP address")
    parser.add_argument("--register", type=int, help="register id from writable.json")
    parser.add_argument("--value", type=float, help="new value in engineering units")
    parser.add_argument("--expect", type=float, help="current value as read on the display")
    parser.add_argument("--site-min", type=float)
    parser.add_argument("--site-max", type=float)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--audit", help="JSONL audit file")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--settle", type=float, default=2.0)
    parser.add_argument("--list", action="store_true", help="list writable registers and exit")
    args = parser.parse_args(argv)
    if args.list:
        for reg, p in ALLOWLIST.items():
            allowed = p.get("allowed_raw") or f"{p['raw_min'] / p['factor']:g}..{p['raw_max'] / p['factor']:g}"
            print(f"{reg}  {p['title']}  {allowed}  {p['info']}")
        return 0
    if None in (args.register, args.value, args.expect):
        parser.error("--register, --value and --expect are required")
    ipaddress.ip_address(args.gateway)
    client = NibeGW(args.gateway, timeout=args.timeout)
    try:
        return run(args, client)
    except Refused as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        return 2
    except Uncertain as error:
        print(f"UNCERTAIN: {error}. The write may have happened; read the display before retrying.", file=sys.stderr)
        return 3
    except Denied as error:
        print(f"DENIED: {error}", file=sys.stderr)
        return 4
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
