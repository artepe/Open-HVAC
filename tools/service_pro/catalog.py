"""Generate read-only Studio point templates using the repository's versioned maps.

python catalog.py [c203.json] [--c203 FILE] [--s203 FILE] [--ouflex mbslave.json]

Modbus profiles come from ouman_203 and the C203 map. USB profiles read the controller's
own objects: C203 / S203 with GETVALUESTRUCT (object/property, engineering units) and
EH-800 / EH-800B with MEASUREMENTS. The Ouflex map gives both Modbus TCP (502, ID 9)
and RPC addresses for the same points.
"""
import argparse
import ast
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from ouman_203 import EH203_READ_ONLY, PROFILE_MAPS, VERSIONS

OUFLEX_GROUPS = {"Physical measures": "Inputs and outputs", "Measures": "Calculations", "Setvalues": "Setpoints",
                 "ManualControl": "Manual control", "Alarms": "Alarms"}


def eh800_names():
    """MEAS_NAMES from the EH-800 service tool, read without importing its serial driver."""
    tree = ast.parse((HERE / "service" / "eh800_tool.py").read_text("utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "MEAS_NAMES" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("MEAS_NAMES missing")


def library(c203=None, s203=None, ouflex=None):
    rows = []
    def add(model, name, key, group, unit, offset, fmt, decimals, fc=3, divisor=None):
        if fmt not in ("u16", "i16", "i32", "u32", "ek1") or not 0 <= offset <= 65535 - fmt.endswith("32"):
            raise ValueError(f"Unknown point format or address at {key}")
        rows.append(dict(profile=model, name=name, key=key, group=group, unit=unit or "",
                         mapping=dict(function=fc, address=offset, format=fmt,
                                      divisor=divisor if divisor is not None else 10**decimals)))

    def add_device(model, name, key, group, unit, source, obj=None, prop=None, address=0, divisor=1):
        mapping = dict(function=3, address=address, format="u16", divisor=divisor, source=source)
        if obj is not None:
            mapping["object"] = obj
        if prop is not None:
            mapping["property"] = prop
        rows.append(dict(profile=model, name=name, key=key, group=group, unit=unit or "", mapping=mapping))

    if c203:
        raw = json.loads(Path(c203).read_text(encoding="utf-8"))
        if (raw["model"], raw["version"], len(raw["points"])) != ("C203", "1.5.4", 764):
            raise ValueError("Expected the C203 1.5.4 point map")
        seen, usb = set(), set()
        for p in raw["points"]:
            if p.get("objectid") is not None and p.get("propertyid") is not None and p["kind"] != "BLOCK":
                ref = (p["objectid"], p["propertyid"])
                if ref not in usb:
                    usb.add(ref)
                    add_device("C203 · 1.5.4 · USB", p["name"], p["technical"], p["group"], p["unit"],
                               "ouflexc", obj=ref[0], prop=ref[1])
            if p["kind"] == "BLOCK" or p["mask"]:
                continue  # calendars and bit masks require a different presentation
            offset = p["offset"]
            fmt = p["kind"].lower().replace("s","i")
            words = 2 if fmt.endswith("32") else 1
            if (p["address"] != offset+1 or words != p["count"] or
                    seen.intersection(range(offset, offset+words)) or not 0 <= p["decimals"] <= 9):
                raise ValueError("Invalid C203 point")
            seen.update(range(offset, offset+words))
            add("C203 · 1.5.4",p["name"],p["technical"],p["group"],p["unit"],offset,fmt,p["decimals"])
    if s203:
        raw = json.loads(Path(s203).read_text(encoding="utf-8"))
        if (raw["model"], raw["version"]) != ("S203 16M", "3.0.10"):
            raise ValueError("Expected the S203 16M 3.0.10 point map")
        usb = set()
        for p in raw["points"]:
            ref = (p["object"], p["property"])
            if ref in usb:
                continue
            usb.add(ref)
            add_device("S203 · 3.0.10 · USB", p["name"], f"{ref[0]}/{ref[1]}", p.get("parent") or "",
                       p.get("unit"), "ouflexc", obj=ref[0], prop=ref[1])
    for model, points in [*PROFILE_MAPS.items(), ("EH-203", EH203_READ_ONLY)]:
        version = VERSIONS.get(model, "1.22–1.x / 2.x")
        for p in points:
            if p.count != 1 or p.offset or p.invalid_raw_values:
                continue
            add(f"{model} · {version}", p.name, p.key, "Settings" if p.writable else "Measurements",
                p.unit, p.address-1, p.kind.replace("s","i"), p.decimals, 3 if p.area == "holding" else 4)
    for model in ("EH-800", "EH-800B"):
        for i, name in enumerate(eh800_names()):
            low = name.lower()
            unit = "%" if "valve" in low else "" if "digital" in low else "°C"
            add_device(f"{model} · USB", name, f"MEASUREMENTS {i + 1}", "Measurements", unit, "eh800", address=i)
    if ouflex:
        raw = json.loads(Path(ouflex).read_text(encoding="utf-8"))
        tag = next((r["name"].split("_")[1:] for r in raw if r["group"] == "System settings"
                    and (r.get("name") or "").startswith("Ouflex_")), ["EK1"])
        version = tag[0] + (" " + ".".join(tag[1:]) if len(tag) > 1 else "")
        seen, rpc = set(), set()
        for r in raw:
            group = OUFLEX_GROUPS.get(r["group"])
            if not group:
                continue  # time programs and system blocks are not single values
            name = (r.get("name") or f"Object {r['object']}/{r['prop']}") + \
                (" · manual" if r["group"] == "ManualControl" else "")
            if r["nreg"] in (1, 2):
                fmt = ("i" if r["signed"] else "u") + ("32" if r["nreg"] == 2 else "16")
                if r["group"] == "Alarms":
                    fmt = "ek1" if r["nreg"] == 1 else None
                span = set(range(r["reg"], r["reg"] + r["nreg"]))
                if fmt and not seen & span and r["reg"] + r["nreg"] <= 65536:
                    seen |= span
                    add(f"Ouflex · {version} · Modbus", name, f"{r['object']}/{r['prop']}", group, "",
                        r["reg"], fmt, 0, divisor=1 if fmt == "ek1" else r["scale"])
            value = r.get("rpc")
            if (isinstance(value, list) and value[0] in (1, 2, 3, 4, 5, 6, 7, 8, 9, 29)
                    and (r["object"], r["prop"]) not in rpc):
                rpc.add((r["object"], r["prop"]))
                add_device(f"Ouflex · {version} · network", name, f"{r['object']}/{r['prop']}", group, "",
                           "ouflex", obj=r["object"], prop=r["prop"])
    return rows


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("c203_positional", nargs="?")
    parser.add_argument("--c203")
    parser.add_argument("--s203")
    parser.add_argument("--ouflex")
    a = parser.parse_args(argv)
    return library(a.c203 or a.c203_positional, a.s203, a.ouflex)


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))
