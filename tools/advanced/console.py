"""Search or read one mapped setting. A change requires its previous reading and an explicit model match."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

PRO = Path(__file__).resolve().parents[1] / "service_pro"
MODELS = {"c203": "C203-1.5.4", "s203": "S203-16M-3.0.10", "f1345": "F1345", "eh800": "EH-800B-3.1.3"}
EXPORTS = ("ffe633c104a41ca884ac7ace5eeca6046153e374325b079d09aad56e568be506",
           "20aa76a70c80acafcc9472ab711dc0d16b0f8c1c24efea18f7f42be0882ac7f3")
WHEEL = "d213e33bcbacee7feb8b369f4cfb71bd45289683fa167f3dfcac37f3099ce55e"


def parse(argv):
    model = argv[0]
    cli = argparse.ArgumentParser(prog=f"advanced.py {model}", allow_abbrev=False, description=__doc__)
    cli.add_argument("action", choices=("list", "read", "set"))
    cli.add_argument("point", nargs="?", type=int, help="Mapped address, object or register")
    cli.add_argument("--find", default="", help="Filter the list by name or number")
    cli.add_argument("--value", type=float, help="New value in engineering units")
    cli.add_argument("--expect", type=float, help="Current value in engineering units")
    cli.add_argument("--confirm", help=f"To send one change, confirm {MODELS[model]}")
    if model == "c203":
        cli.add_argument("--maps", required=True, type=Path, help="Folder with both original v154 XML files")
        cli.add_argument("--port", help="Port shown by the operating system")
        cli.add_argument("--rtu-unit", type=int, help="Use RTU instead of Mini USB, with this unit ID")
    if model == "f1345":
        cli.add_argument("--wheel", required=True, type=Path, help="Local nibe 2.25.0 wheel")
    if model == "eh800":
        cli.add_argument("--port", required=True, help="Mini USB port on macOS. Values are raw integers")
    a = cli.parse_args(argv[1:])
    if a.action == "set":
        if (a.confirm != MODELS[model] or any(v is None or not math.isfinite(v) for v in (a.value, a.expect))
                or a.value == a.expect):
            cli.error(f"Check --value, --expect and --confirm {MODELS[model]}")
    elif any(v is not None for v in (a.confirm, a.value, a.expect)):
        cli.error("Use set for changes")
    if a.action != "list" and (a.point is None or a.find):
        cli.error("Specify exactly one mapped point")
    if a.action == "list" and a.point is not None:
        cli.error("Use --find to filter the list")
    if model == "c203":
        if a.action != "list" and not a.port:
            cli.error("Select an explicit --port")
        if a.rtu_unit is not None and not 1 <= a.rtu_unit <= 247:
            cli.error("Check the RTU unit ID")
    return a


def choose(a, items):
    if a.action == "list":
        for key, desc in items.items():
            line = f"{key:5d}   {desc}"
            if a.find.casefold() in line.casefold():
                print(line)
        return
    if a.point not in items:
        raise ValueError("No matching writable point in this profile")
    if a.action == "set":
        print(f"{a.point}   {items[a.point]}   {a.expect:g} → {a.value:g}", flush=True)
    return True


def describe(p):
    choices = p.get("enum") or f"{p['min']}…{p['max']}"
    return f"{p['name']}  ·  {choices} {p.get('unit') or ''}".strip()


def c203(a, home):
    import c203_map
    doc = c203_map.convert(a.maps)
    if tuple(doc["sources"].values()) != EXPORTS:
        raise ValueError("Use the original pair of C203 1.5.4 exports")
    usb = a.rtu_unit is None
    points = {p["address"]: p for p in doc["points"] if p["writable"] and (not usb or p["objectid"])}
    if not choose(a, {key: describe(p) for key, p in points.items()}):
        return
    import c203_rtu
    import c203_usb
    driver = c203_usb if usb else c203_rtu
    p = points[a.point]
    if a.action == "set":
        with TemporaryDirectory() as folder:
            (Path(folder) / "c203.json").write_text(json.dumps(doc), encoding="utf-8")
            service = driver.Service(folder, home)
            try:
                result = service.write(dict(address=a.point, port=a.port, unit=a.rtu_unit,
                                            value=a.value, expected=a.expect))
                return result["value"]
            finally:
                service.close()
    if usb:
        with driver.Session(a.port) as session:
            meta = driver.identity(session)
            if meta.get("description") != "C203" or meta.get("application") != "1.5.4":
                raise ValueError("Expected C203 1.5.4")
            record = session.struct(p["objectid"], p["propertyid"])
            if record["flags"] != 0:
                raise ValueError("Invalid point status")
            return record["value"]
    device = next((p for p in driver.ports() if p["port"] == a.port), None)
    if device is None:
        raise ValueError("Select a detected RTU adapter")
    with driver.Reader(device, a.rtu_unit) as bus:
        return driver.decode(p, bus.read(p["offset"], p["count"]))[0]


def eh800_settings(a, service):
    """Only listed heating settings. Do not query arbitrary property IDs or read account fields."""
    device = service._dev({"port": a.port})
    info = device.info()["devinfo"]
    if not (re.search(r"\bEH[- ]?800B\b", info, re.I) and re.search(r"\bV?3\.1\.3\b", info, re.I)):
        raise ValueError("Expected EH-800B 3.1.3")
    rows = service._parse_catalog(device)
    if not rows:
        raise ValueError("No matching controller catalogue")
    excluded = {4, 132, 133, 219, 220, 335, 361, 369, 370, 371, 401, 402, 405}
    heating = re.compile(r"L[12]_(HUONEASETUSARVO|MENOVEDEN_ASETUSARVO|KOTONA_POISSA_MENOVESI|"
                         r"HUONE_PUDOTUS_[12]|VAPAA_PUDOTUS_(0|HUONE)|MENOVEDEN_MAKS_MUUTOSNOPEUS)")
    known = {54, 55, 56, 57, 58, 67, 69, 71, 73, 75, 91, 92, 126, 127, 134}
    items = {}
    for row in rows:
        pid = row["id"]
        if (row["kind"] == "setting" and pid not in excluded
                and re.fullmatch(r"L[12]_[A-Z0-9_]+", row["raw_name"])
                and (pid in known or heating.fullmatch(row["raw_name"]))):
            if pid in items:
                raise ValueError("Ambiguous setting in controller catalogue")
            items[pid] = row
    if not choose(a, {pid: f"{p['raw_name']}  ·  {p['min']}…{p['max']} raw" for pid, p in items.items()}):
        return
    p = items[a.point]
    record = device.get_property(a.point)
    if record["name"] != p["raw_name"] or record["min"] is None or record["max"] is None:
        raise ValueError("The live property does not match the controller catalogue")
    low, high = max(p["min"], record["min"]), min(p["max"], record["max"])
    if low >= high or not low <= record["value"] <= high:
        raise ValueError("Inconsistent property range")
    if a.action == "read":
        print(f"Raw integer range {low}…{high}")
        return record["value"]
    if record["value"] != a.expect or int(a.value) != a.value or not low <= a.value <= high:
        raise ValueError("Check original reading, raw integer and both ranges")
    if a.point == 92:
        print("Manual position 92 can cause delayed valve motion even if restored. "
              "Monitor the valve and supply temperature.", file=sys.stderr, flush=True)
    entry = dict(kind="property", id_prop=a.point, name=record["name"], min=low, max=high,
                 previous=record["value"], written=int(a.value))
    if device.get_property(a.point) != record:
        raise ValueError("EH-800B reading changed")
    result = service._write_property(device, entry)
    if result["result"] != "ok" or result["name"] != record["name"]:
        raise OSError("Unconfirmed EH-800B write. Check the controller")
    return result["readback"]


def eh800(a, home):
    import eh800_tool
    return eh800_settings(a, eh800_tool.EH800(home))


def s203(a, home):
    import s203_usb as driver
    doc = json.loads(driver.DEFAULT_MAP.read_bytes())
    if doc["model"] != driver.MODEL or doc["version"] != driver.APP:
        raise ValueError("Expected an S203 16M map")
    points = {p["object"]: p for p in doc["points"] if p["property"] == 85 and driver.writable(p)}
    if not choose(a, {key: describe(p) for key, p in points.items()}):
        return
    p = driver.mapped_point(driver.DEFAULT_MAP, a.point, 85)
    if a.action == "set":
        driver.check_value(p, a.value)
        driver.check_value(p, a.expect)
    con = driver.Console.open(write=a.action == "set")
    try:
        con.identify()
        if a.action == "read":
            value = con.get(a.point, 85)
            if not value:
                raise ValueError("No valid setting reply")
            return value["value"]
        with (home / "s203.jsonl").open("a", encoding="utf-8") as log:
            def record(phase):
                log.write(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(), phase=phase,
                                          point=a.point, before=a.expect, target=a.value)) + "\n")
                log.flush()
                os.fsync(log.fileno())
            record("attempt")
            result = driver.set_value(con, p, a.value, a.expect)
            if not result["ok"]:
                raise OSError("Unconfirmed S203 write. Inspect the panel")
            record("confirmed")
            return float(result["after"])
    finally:
        con.port.close()


def f1345(a, home):
    import nibe_map
    if sha256(a.wheel.read_bytes()).hexdigest() != WHEEL:
        raise ValueError("Select the original nibe 2.25.0 wheel")
    doc, _ = nibe_map.convert(a.wheel)
    regs = {int(k): p for k, p in doc["registers"].items() if p.get("write") is True}
    if not choose(a, {k: f"{v['title']}  ·  {v['min']/v['factor']:g}…{v['max']/v['factor']:g} "
                        f"{v.get('unit', '')}" for k, v in regs.items()}):
        return
    if sys.platform != "darwin":
        raise ValueError("Live F1345 USB sessions require macOS")
    import nibe_emmy
    factor = regs[a.point]["factor"]
    with TemporaryDirectory() as folder:
        (Path(folder) / "nibe_f1345.json").write_text(json.dumps(doc), encoding="utf-8")
        service = nibe_emmy.Service(folder, home)
        service.root = PRO / "nibe"  # Start the shipped session holder with the verified temporary map.
        try:
            service.start()
            raw = service.read([a.point])[a.point]
            if type(raw) is not int:
                raise ValueError("No valid register reading")
            if a.action == "read":
                return raw / factor
            if raw / factor != a.expect:
                raise ValueError("F1345 reading changed")
            service.allow(True)
            result = service.write(dict(reg=a.point, value=a.value, expect=raw))
            if not result["ok"]:
                raise OSError("Unconfirmed F1345 write. Inspect the panel")
            return result["readback"] / factor
        finally:
            service.allow(False)
            service.close()


def main(argv):
    model = argv[0]
    args = parse(argv)
    sys.path.insert(0, str(PRO / {"f1345": "nibe", "eh800": "service"}.get(model, model)))
    home = Path.home() / ".openhvac" / "advanced"
    if args.action != "list" or model == "eh800":
        os.umask(0o077)
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        if model == "c203" and args.action != "list":
            import c203_rtu
            try:
                value = c203(args, home)
            except c203_rtu.DeviceException as err:
                raise ValueError(f"Controller declined this request ({err})") from err
        else:
            value = {"s203": s203, "c203": c203, "f1345": f1345, "eh800": eh800}[model](args, home)
        if args.action != "list":
            if value is None or (args.action == "set" and float(value) != args.value):
                raise ValueError("No verified readback")
            print(f"{MODELS[model]} · {args.point} = {value}")
    except (OSError, RuntimeError, ValueError, LookupError, OverflowError, ImportError) as err:
        raise SystemExit(f"{err}. Check the panel before another operation.") from err


if __name__ == "__main__":
    main(sys.argv[1:])
