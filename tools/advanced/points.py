"""Inspect a private Ouflex map or change a reviewed application setting with local evidence."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path

if Path(__file__).with_name("fieldbus").is_dir():
    from .fieldbus import modbus, pointmap
    from .fieldbus.session import Session
else:
    from custom_components.ouman_ouflex import modbus, pointmap
    from custom_components.ouman_ouflex.session import Session


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def read_map(text):
    json.loads(text, object_pairs_hook=unique)
    doc, points = pointmap.load_map(text)
    ident = doc["identity"]
    if ident["model"] not in ("Ouflex", "Ouflex A") or any(
        ident[k].strip().lower() in ("unknown", "example", "unspecified", "*")
        for k in ("application", "firmware")
    ):
        raise ValueError("An exact model, application and firmware are required")
    used = set()
    for p in points:
        addresses = {(p.area, p.offset + index) for index in range(p.count)}
        if used.intersection(addresses):
            raise ValueError("Overlapping map points")
        used.update(addresses)
    return doc, points


def verify_device(bus, ident):
    values = bus.identify()["objects"]
    if (str(values.get("0", "")).strip().lower() != "ouman"
            or values.get("1", "").strip() != ident["model"]
            or values.get("2", "").strip() != ident["firmware"]):
        raise ValueError("FC43 vendor, product or revision mismatch")


def transact(bus, doc, points, policy, key, *, expected=None, value=None, confirm=None):
    """Use a documented, read-only application identifier, never the sensor being adjusted."""
    ident = doc["identity"]
    if not isinstance(policy, dict) or not policy:
        raise ValueError("Provide the approved site policy")
    session = Session(bus, doc, points, policy, enabled=True, physical=True)
    point = session.permitted(key)
    evidence = policy["points"][key]
    if not all(isinstance(item, str) and item.strip() for item in
               (point.source, evidence["documentation"], evidence["reviewed_by"])):
        raise ValueError("Provide the source, commissioning evidence and reviewer")
    if (doc.get("imported_permissions_only") or point.entity not in ("number", "select", "switch")
            or point.metadata.get("write_authorized") is not True or point.manual_reg is not None
            or point.metadata.get("operation") != "value" or point.minimum >= point.maximum):
        raise ValueError("Only explicitly authorized application settings are supported")
    guard = policy["application_guard"]
    marker = session.point(guard["key"])
    if (marker.access != "R" or marker.entity != "sensor"
            or not isinstance(marker.source, str) or not marker.source.strip()
            or marker.metadata.get("operation") != "application_id" or marker.decimals
            or type(guard["value"]) is not int):
        raise ValueError("Require a documented read-only application identifier")
    applying = value is not None
    if applying:
        if confirm != ident["application"] or not callable(bus.audit):
            raise ValueError("Application confirmation and audit required")
        for item in (expected, value):
            if (type(item) not in (int, float) or not math.isfinite(item)
                    or (point.entity in ("select", "switch") and item != int(item))):
                raise ValueError("Provide two valid setting values")
            pointmap.encode(item, point)
        if expected == value:
            raise ValueError("No change requested")
    verify_device(bus, ident)
    if session.read(marker.key)[1] != guard["value"]:
        raise ValueError("Wrong application identifier")
    raw, current = session.read(key)
    if pointmap.encode(current, point) != raw:
        raise ValueError("Invalid setting on the controller")
    if not applying:
        return current
    if current != expected:
        raise ValueError("Reading changed")
    # Journal before the final identity check. Session rereads the setting and verifies every word.
    bus.audit({"phase": "intent", "before": current, "requested": value, "address": point.offset})
    verify_device(bus, ident)
    if session.read(marker.key)[1] != guard["value"]:
        raise ValueError("Application changed")
    return session.write(key, value, expected=expected)["interpreted"]


def journal(path):
    def record(event):
        row = {k: event[k] for k in ("phase", "address", "before", "requested", "function_code", "success",
                                    "interpreted") if k in event}
        row["time"] = datetime.now(timezone.utc).isoformat()
        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf-8") as file:
            file.write(json.dumps(row, allow_nan=False) + "\n")
            file.flush()
            os.fsync(file.fileno())
    return record


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=("list", "read", "set"))
    cli.add_argument("map", type=Path)
    cli.add_argument("--policy", type=Path)
    cli.add_argument("--host")
    cli.add_argument("--port", type=int, default=502)
    cli.add_argument("--unit", type=int)
    cli.add_argument("--key")
    cli.add_argument("--value", type=float)
    cli.add_argument("--expect", type=float)
    cli.add_argument("--confirm", help="Exact application name from the installed project")
    cli.add_argument("--journal", type=Path)
    a = cli.parse_args()
    args = (a.expect, a.value, a.journal, a.confirm)
    if a.action == "set" and any(v is None for v in args):
        cli.error("Use --expect, --value, --journal and --confirm together")
    if a.action != "set" and any(v is not None for v in args):
        cli.error("Only set accepts change options")
    try:
        doc, points = read_map(a.map.read_text(encoding="utf-8"))
        if a.action == "list":
            print("Normalized map SHA-256", pointmap.map_digest(doc))
            for p in points:
                print(p.key, p.name, p.access, p.entity, p.minimum, p.maximum)
            return
        if not a.policy or not a.host or not a.key or not a.unit or not 1 <= a.unit <= 247:
            cli.error("Select an approved policy, host, unit and point key")
        policy = json.loads(a.policy.read_bytes(), object_pairs_hook=unique)
        bus = modbus.Client(a.host, a.port, a.unit, audit=journal(a.journal) if a.journal else None)
        print(a.key, transact(bus, doc, points, policy, a.key, expected=a.expect, value=a.value, confirm=a.confirm))
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError, OSError, modbus.ModbusError) as err:
        cli.error(f"{err}. Check the panel before another operation")


if __name__ == "__main__":
    main()
