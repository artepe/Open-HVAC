"""Build the OmaKierto bench application offline, using a local Oma EK1 TESTI backup.

Accepts the two recorded program graphs with or without the panel game.
No device access. Only the two calculated internal valve commands belong to this example.
"""

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

import ouflex_blocks as blocks
import ouflex_compiler as compiler
import ouflex_model as model
from ouflex_model import Record, TextObject, require
from ouflex_package import DEVICE_OBJECT, ETHERNET, application_names

NAME, VERSION = "OmaKierto", "0.6.0"
BASE_XML = "fadb4ee8de0f328caef271b2eb4dcde2514254eb0c596515a8957f7dcbedd74c"
GAME_XML = "d9d928d138440de0d45dab8a6d3e74ff2473d6769561131f3fb3e7c445c3a1e9"
MAIN, PAGE, PROGRAM = 122486853, 122486857, 67436563
CONFIG = "objects/basicobjects/configurationobjects/Object"
PROGRAMS = "objects/basicobjects/programobjects/Object"
ANALOG = "objects/basicobjects/processobjects/" + model.AV
SOFT = f"objects/{NAME}/objects/{model.SOFT}"
TITLE = "OmaKierto TESTI"
INPUTS = dict(Outdoor=9240832, RadiatorWater=9240833, FloorWater=9240834, Trim=9240841, SummerAt=9240842)
CONSTANTS = dict(Zero=0, One=1, Full=100, RadBase=43, RadMin=22, RadMax=60, RadGain=10,
                 FloorBase=28, FloorSlope=-0.25, FloorMin=20, FloorMax=35, FloorGain=20)

# Blocks run in order. Only the five analog settings above come from outside this group.
BLOCKS = (
    ("Summer", "GreaterOrEqual", ("Outdoor", "SummerAt")),
    ("Mode", "SwitchAn", ("Summer", "Zero", "One")),
    ("RadCurve", "Subtract", ("RadBase", "Outdoor")),
    ("RadShift", "Add", ("RadCurve", "Trim")),
    ("RadiatorTarget", "Limit", ("RadShift", "RadMin", "RadMax")),
    ("FloorDelta", "Multiply", ("Outdoor", "FloorSlope")),
    ("FloorShift", "Add", ("FloorBase", "FloorDelta", "Trim")),
    ("FloorTarget", "Limit", ("FloorShift", "FloorMin", "FloorMax")),
    ("RadError", "Subtract", ("RadiatorTarget", "RadiatorWater")),
    ("RadP", "Multiply", ("RadGain", "RadError")),
    ("RadDemand", "Limit", ("RadP", "Zero", "Full")),
    ("RadiatorValve", "SwitchAn", ("Summer", "RadDemand", "Zero")),
    ("FloorError", "Subtract", ("FloorTarget", "FloorWater")),
    ("FloorP", "Multiply", ("FloorGain", "FloorError")),
    ("FloorDemand", "Limit", ("FloorP", "Zero", "Full")),
    ("FloorValve", "SwitchAn", ("Summer", "FloorDemand", "Zero")),
)

# Label, signal and optional editing limits in degrees Celsius.
ROWS = (
    ("Ulko (sim.)", "Outdoor", (-30, 25)),
    ("Tila", "Mode", None),
    ("Käyrän siirto", "Trim", (-5, 5)),
    ("Kesäraja", "SummerAt", (10, 25)),
    ("Patteri tavoite", "RadiatorTarget", None),
    ("Patteri meno (sim.)", "RadiatorWater", (10, 75)),
    ("Patteri ventt. sim.", "RadiatorValve", None),
    ("Lattia tavoite", "FloorTarget", None),
    ("Lattia meno (sim.)", "FloorWater", (10, 45)),
    ("Lattia ventt. sim.", "FloorValve", None),
)


def emit_group(files, root):
    ids, types, records = dict(INPUTS), dict.fromkeys(INPUTS, "real"), []

    def point(name, kind, value=0):
        require(name not in ids, f"duplicate signal {name}")
        oid = 549786000 + len(records)
        ids[name], types[name] = oid, kind
        records.append(Record.softpoint(oid, f"{NAME}.{name}".encode(), {"real": 8, "binary": 29}[kind], value))

    for name, value in CONSTANTS.items():
        point(name, "real", value)
    group = ET.SubElement(root, "application", name=NAME, priority="0", execution_interval="1000",
                          number_of_primitives=str(len(BLOCKS)))
    for name, kind, sources in BLOCKS:
        blocks.library(files, kind)
        pins = []
        pending = iter(sources)
        for port in blocks.PORTS[kind].values():
            if port.direction == "input":
                key = next(pending, None)
                require(not port.written and (port.optional if key is None else types.get(key) == port.type),
                        f"bad source for {name}.{port.name}")
                pins.append((port.name, 0, ids[key] if key else 0))
            else:
                require(port.direction == "output", f"unsupported port {port.name}")
                key = name if port.name == "Output" else f"{name}_{port.name}"
                point(key, port.type)
                pins.append((port.name, 1, ids[key]))
        require(next(pending, None) is None, f"too many sources for {name}")
        compiler.primitive(group, f"{NAME}.{name}", kind, pins)
    root.find("number_of_applications").text = str(len(root.findall("application")))
    files[model.XML] = model.xml_bytes(root)
    files[SOFT] = b"".join(record.raw for record in records)
    files[PROGRAMS + str(PROGRAM)] = TextObject.build(PROGRAM, NAME, usage=32768).encode()
    return ids


def emit_page(files, menu, ids):
    labels, refs, styles = [], [], []
    for label, key, limits in ROWS:
        labels.append(label)
        refs.append(model.reference(ids[key]))
        if limits:
            lo, hi = limits
            style = "{PT=3{MI=%d{MA=%d{UN=0{DS=1{BV=0{PI=85{" % (lo, hi)
            if key in ("Trim", "SummerAt"):
                value = 0 if key == "Trim" else 18
                files[ANALOG] += Record.setting(ids[key], f"{NAME}.{key}".encode(), value, label.encode(),
                                                unit="°C", minimum=lo, maximum=hi, increment=0.5).raw
        elif key == "Mode":
            style = "{PT=2{DS=0{BV=0{PI=85{EN(Lämmitys#0$Kesä#1({"
        else:
            style = "{PT=2{UN=%d{DS=1{BV=0{PI=85{" % int(key.endswith("Valve"))
        styles.append(style)
    files[CONFIG + str(PAGE)] = TextObject.build(PAGE, NAME + "Menu", persistent=1, description=TITLE,
                                                 items=refs, labels=labels, formats=styles).encode()
    for number, row in ((211, [str(v).encode() for v in model.reference(PAGE, 0)]),
                        (210, [TITLE.encode()]), (566, [b"{PT=1{DS=0{"])):
        prop = menu.one(number)
        require(prop.extent == 9, "unexpected main menu length")
        prop.extent += 1
        prop.rows = [(0, row)] + [(i + 1, values) for i, values in prop.rows]
    files[CONFIG + str(MAIN)] = menu.encode()


def remove_game(files, old, menu):
    """Remove only the recognized extra program, action setting and menu page."""
    require(old.objects[67436562].name == b"Yovahti" and old.objects[122486856].name == b"YovahtiPeli"
            and old.objects[9240840].name == b"Yovahti.Action", "unexpected game objects")
    require(menu.fields()["items"][0][1] == b"122486856", "unexpected game link")
    for number in (210, 211, 566):
        prop = menu.one(number)
        require(prop.extent == 10, "unexpected menu shape")
        prop.rows = [(i - 1, row) for i, row in prop.rows[1:]]
        prop.extent -= 1
    old.root.remove(old.root.findall("application")[-1])
    old.root.find("number_of_applications").text = "18"
    require(model.digest(model.xml_bytes(old.root)) == BASE_XML, "unknown underlying EK1 graph")
    for path in (PROGRAMS + "67436562", CONFIG + "122486856", "objects/Yovahti/objects/" + model.SOFT):
        del files[path]
    files[ANALOG] = b"".join(row.raw for row in old.tables[ANALOG] if row.oid != 9240840)


def build(source):
    digest = model.digest(source.get(model.XML, b""))
    require(digest in (BASE_XML, GAME_XML), "expected the Oma EK1 TESTI bench graph")
    files = dict(source)
    old = model.Device(source)
    old.audit()
    compiler.neutral_outputs(old, initialize=False)
    require(old.unit == 9 and len(old.board) == 35 and len(old.mapping) == 299, "unknown bench map")
    device = old.objects[33554538]
    require(device.scalar(12) == (b"0.5.0" if digest == GAME_XML else b"0.4.0"), "unexpected version")
    menu = old.objects[MAIN]
    if digest == GAME_XML:
        remove_game(files, old, menu)
    require(menu.fields()["items"][0][1] == b"122486855", "missing EK1 test page")
    require(not {PAGE, PROGRAM, INPUTS["Trim"], INPUTS["SummerAt"]}.intersection(old.objects),
            "reserved ID already used")
    for key, name in (("Outdoor", "Ulko"), ("RadiatorWater", "L1"), ("FloorWater", "L2")):
        require(old.objects[INPUTS[key]].name == f"OmaEK1.{name}".encode(), "unexpected input")
    ids = emit_group(files, old.root)
    emit_page(files, menu, ids)
    device.one(12).rows[0][1][0] = VERSION.encode()
    files[DEVICE_OBJECT] = device.encode()
    check = model.Device(files)
    check.audit()
    check.check_softpoints()
    check.check_values()
    compiler.neutral_outputs(check, initialize=False)
    require(not check.empty_texts(), "empty value labels")
    require(all(files[key] == source[key] for key in (model.MAP, model.BOARD, ETHERNET)), "map or network changed")
    require(not {9240840, 67436562, 122486856}.intersection(check.objects), "game object remained")
    internal = set(ids.values()) - set(INPUTS.values())
    require(not set(ids.values()).intersection(row[0] for row in check.mapping + check.board), "mapped point")
    for name, _, direction, oid, _, _ in check.pins:
        require(not direction or oid not in compiler.OUTPUTS, "physical output connection")
        if name.startswith(NAME + "."):
            require(not direction or oid in internal, "external write")
    return files, ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("destination", type=Path, help="new, private local Device directory")
    args = parser.parse_args()
    require(not args.destination.resolve().is_relative_to(args.backup.resolve()), "keep the backup separate")
    files, _ = build(model.read_files(args.backup)[0])
    args.destination.mkdir(parents=True, mode=0o700)
    for folder in model.application_dirs(application_names(files[model.XML])):
        (args.destination / folder).mkdir(parents=True, exist_ok=True)
    for path, data in files.items():
        target = args.destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    require(model.read_files(args.destination)[0] == files, "local copy changed")
    print(f"{TITLE} {VERSION} · {len(BLOCKS)} blocks · {len(files)} files")


if __name__ == "__main__":
    main()
