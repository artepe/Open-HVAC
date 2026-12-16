#!/usr/bin/env python3
"""Change one allowlisted F1355 setting through a NibeGW gateway, with preview, checks and readback.

Default is a read-only preview. A write needs --apply and typing APPLY.
Exit codes: 0 ok/preview, 2 refused by a check (nothing written), 3 uncertain after the write request
(inspect the display before retrying), 4 denied by the pump, 5 readback mismatch,
6 no answer before writing (nothing written), 7 local UDP port busy.
"""
import argparse
import ipaddress
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from nibegw import Denied, NibeGW, PortBusy, Uncertain

ALLOWLIST = json.loads(Path(__file__).with_name("writable.json").read_text(encoding="utf-8"))["registers"]

# new <op> value of the related register. Own curve: P1 = 47026 (coldest) ... P7 = 47020; supply falls P1 -> P7.
RELATIONS = {47015: [(47019, "<")], 47019: [(47015, ">")]}
for _reg in range(47020, 47027):
    RELATIONS[_reg] = ([(_reg + 1, "<=")] if _reg < 47026 else []) + ([(_reg - 1, ">=")] if _reg > 47020 else [])
OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b}


class Refused(Exception):
    pass


class NoAnswer(Exception):
    pass


def to_raw(point, value):
    raw = round(value * point["factor"])
    if abs(raw / point["factor"] - value) > 1e-9:
        raise Refused(f"{value} is not a multiple of 1/{point['factor']}")
    return raw


def show(point, raw):
    return f"{raw / point['factor']:g}{(' ' + point['unit']) if point['unit'] else ''} (raw {raw})"


def check(point, current, new, site_min=None, site_max=None, related=()):
    """Return the reasons the change is refused (empty = allowed). related: (register, op, raw value)."""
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
    for register, op, other in related:
        if not OPS[op](new, other):
            reasons.append(f"must be {op} {ALLOWLIST[str(register)]['title']} ({other} raw)")
    if new == current:
        reasons.append("new value equals current value")
    return reasons


def run(args, client, confirm=input, out=print, log=lambda stage, **fields: None):
    register = str(args.register)
    if register not in ALLOWLIST:
        raise Refused(f"register {register} is not in writable.json")
    point, reg = ALLOWLIST[register], int(register)
    size = point["size"]
    expect, new = to_raw(point, args.expect), to_raw(point, args.value)

    def read_before_write(number):
        try:
            return client.read(number, ALLOWLIST[str(number)]["size"])
        except Uncertain as error:
            raise NoAnswer(f"no answer reading {number}: {error}")

    current = read_before_write(reg)
    log("read", raw=current)
    out(f"{register} {point['title']}: current {show(point, current)}, proposed {show(point, new)}")
    if current != expect:
        raise Refused(f"current value {show(point, current)} differs from --expect {show(point, expect)}")
    related = [(other, op, read_before_write(other)) for other, op in RELATIONS.get(reg, [])]
    reasons = check(point, current, new, args.site_min, args.site_max, related)
    if reasons:
        raise Refused("; ".join(reasons))
    if not args.apply:
        out("Preview only: nothing written. Add --apply to write.")
        return 0
    if confirm("Type APPLY to write this value: ").strip() != "APPLY":
        raise Refused("not confirmed")
    again = read_before_write(reg)
    if again != current:
        raise Refused(f"value changed to {show(point, again)} while waiting for confirmation")
    log("write", before=current, after=new)
    client.write(reg, new, size)
    time.sleep(args.settle)
    readback = client.read(reg, size)
    log("readback", raw=readback)
    if readback != new:
        out(f"READBACK MISMATCH: {show(point, readback)}. Check the display; restore with --expect {readback / point['factor']:g}.")
        return 5
    out(f"Written and verified: {show(point, readback)}. Undo: --expect {args.value:g} --value {args.expect:g}")
    return 0


def execute(args, client, confirm=input, out=print, err=None):
    """Run with audit logging of the final outcome; map exceptions to exit codes."""
    err = err or (lambda text: print(text, file=sys.stderr))
    audit = open(args.audit, "a", encoding="utf-8") if args.audit else None

    def log(stage, **fields):
        if audit:
            audit.write(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(), register=args.register,
                                        stage=stage, **fields)) + "\n")
            audit.flush()
    try:
        code = run(args, client, confirm, out, log)
        log("outcome", result={0: "ok" if args.apply else "preview", 5: "readback_mismatch"}.get(code, code))
        return code
    except Refused as error:
        log("outcome", result="refused", reason=str(error))
        err(f"REFUSED: {error}")
        return 2
    except NoAnswer as error:
        log("outcome", result="no_answer_nothing_written", reason=str(error))
        err(f"NO ANSWER: {error}. Nothing was written.")
        return 6
    except Uncertain as error:
        log("outcome", result="uncertain", reason=str(error))
        err(f"UNCERTAIN: {error}. The write may have happened; read the display before retrying.")
        return 3
    except Denied as error:
        log("outcome", result="denied", reason=str(error))
        err(f"DENIED: {error}")
        return 4
    finally:
        if audit:
            audit.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gateway", help="NibeGW IP address")
    parser.add_argument("--register", type=int, help="register id from writable.json")
    parser.add_argument("--value", type=float, help="new value in engineering units")
    parser.add_argument("--expect", type=float, help="current value as read on the display")
    parser.add_argument("--site-min", type=float)
    parser.add_argument("--site-max", type=float)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--audit", help="JSONL audit file")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--settle", type=float, default=2.0)
    parser.add_argument("--listen-port", type=int, default=9999,
                        help="local UDP port the gateway answers to (stop nibe_live.py if it uses the same port)")
    parser.add_argument("--list", action="store_true", help="list writable registers and exit")
    args = parser.parse_args(argv)
    if args.list:
        for reg, p in ALLOWLIST.items():
            allowed = p.get("allowed_raw") or f"{p['raw_min'] / p['factor']:g}..{p['raw_max'] / p['factor']:g}"
            print(f"{reg}  {p['title']}  {allowed}  {p['info']}")
        return 0
    if None in (args.gateway, args.register, args.value, args.expect):
        parser.error("--gateway, --register, --value and --expect are required")
    ipaddress.ip_address(args.gateway)
    try:
        client = NibeGW(args.gateway, listen=("0.0.0.0", args.listen_port), timeout=args.timeout)
    except PortBusy as error:
        print(f"PORT BUSY: {error}", file=sys.stderr)
        return 7
    try:
        return execute(args, client)
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
