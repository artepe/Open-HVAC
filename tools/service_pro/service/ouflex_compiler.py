"""Offline Ouflex application compiler prototype for the legacy 1.8.6 bench profile."""

import argparse
import copy
import json
import operator
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import ouflex_model as model
from ouflex_model import AV, SOFT, XML, Device, Record, digest, read_files, require, xml_bytes

FACTORY_XML = "90d7cbb88b077a91f6844cc49dbf887e554c6671fa398f04e093e71695e5aef1"
EK1_XML = "0fdc8137643df6d7315d6b9d1a55e70cf55d239ee1d8fe15068b332e83c558c1"
ADD = "primitivetypes/libOumanComponents.Add.so"
ADD_HASH = "707ca75bcea66420f5882cade1785722fb14cf446f286a5209854348193581da"
AV_START, SOFT_START = 0x008D0100, 0x20C50800
OPERATIONS = {
    "Add": (operator.add, "HeatingControl.Add2", ADD_HASH),
    "Subtract": (operator.sub, "HeatingControl.Subtract", "bf68cb8f8c298e7031751f7535e397c184b6e0d272abd132f85fe5b1de6b4cfd"),
    "Multiply": (operator.mul, "HeatingControl.Multiply2", "3f9b52a6f6ab03917596790e68e4d0d6b6af82a244dbe808fc12659b6117df6a"),
}
OUTPUTS = {*range(5046272, 5046278), *range(17629184, 17629194)}
PROGRAM = 67436544


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", value),
            f"invalid identifier {value!r}")
    require(value.lower() not in ("basicobjects", "deviceobject"), "reserved identifier")
    return value


def f32(n):
    return struct.unpack("<f", struct.pack("<f", n))[0]


def validate(graph):
    """Return producer order, symbol table and simulated values. Allow forward references."""
    require(isinstance(graph, dict) and set(graph) == {"schema", "name", "variables", "blocks"}
            and type(graph["schema"]) is int and graph["schema"] == 1, "expected graph schema 1")
    identifier(graph["name"])
    variables, blocks = graph["variables"], graph["blocks"]
    require(isinstance(variables, dict) and 2 <= len(variables) <= 64, "expected 2 to 64 variables")
    require(isinstance(blocks, list) and 1 <= len(blocks) <= 64, "expected 1 to 64 blocks")
    ids, values, pending = {}, {}, {}
    for i, key in enumerate(sorted(variables)):
        n = variables[key]
        require(type(n) in (float, int) and 0 <= n <= 100, f"{key} must be a number in 0..100")
        ids[identifier(key)] = AV_START + i
        values[key] = f32(n)
    for block in blocks:
        require(isinstance(block, dict) and set(block) == {"name", "op", "inputs"}
                and isinstance(block["op"], str) and block["op"] in OPERATIONS,
                "supported operations are Add, Subtract and Multiply")
        name, args = identifier(block["name"]), block["inputs"]
        require(name not in ids and name not in pending, f"duplicate symbol {name}")
        require(isinstance(args, list) and len(args) == 2, "each operation needs two inputs")
        pending[name] = (block["op"], identifier(args[0]), identifier(args[1]))
    symbols = {*ids, *pending}
    require(len({x.lower() for x in symbols}) == len(symbols), "ambiguous symbol names")
    order = []
    while pending:
        for name, (op, left, right) in list(pending.items()):
            require(left in symbols and right in symbols, f"unknown input to {name}")
            if left in ids and right in ids:
                values[name] = f32(OPERATIONS[op][0](values[left], values[right]))
                require(-100 <= values[name] <= 100, f"bench result {name} is outside -100..100")
                ids[name] = SOFT_START + len(order)
                order.append((name, op, left, right))
                del pending[name]
                break
        else:
            raise ValueError("cyclic graph")
    return order, ids, values


def variable(template, oid, name, value):
    require(isinstance(template, Record) and template.kind == AV and
            struct.unpack_from("<ff", template.raw, 290) == (100.0, 0.0) and
            [t for t, _ in template.priorities()] == [0] * 15 + [2], "unknown analog template")
    data = bytearray(template.raw)
    struct.pack_into("<f", data, 286, value)
    struct.pack_into("<f", data, 482, value)
    # Two fixed text fields in the donor retain the old project labels.
    data[508:636] = b"\0" * 128
    data[1148:1276] = name.ljust(128, b"\0")
    return Record(AV, oid, name, bytes(data)).encode()


def neutral_outputs(device, *, initialize):
    """Only touches the private parsed copy. Never issue an I/O command."""
    require({o for o in device.objects if o >> 22 in (1, 4)} == OUTPUTS and
            {r[0] for r in device.board if r[0] >> 22 in (1, 4)} == OUTPUTS,
            "unexpected output inventory")
    for oid in OUTPUTS:
        obj = device.objects[oid]
        slots = obj.one(87)
        require((slots.tag, slots.extent) == ("Q", 16) and
                [i for i, _ in slots.rows] == list(range(16)), f"unknown priorities on {oid}")
        zero = b"0.0000" if oid >> 22 == 1 else b"0"
        expected = [(i, [b"0"]) for i in range(15)] + [(15, [b"2" if oid >> 22 == 1 else b"1", zero])]
        if initialize:
            slots.rows = expected
            for prop, value in [(85, zero), (111, b"0")]:
                obj.scalar(prop)
                obj.one(prop).rows = [(0, [value])]
        require(slots.rows == expected and all(float(obj.scalar(k)) == 0 for k in (85, 104, 111, 81, 553)),
                f"non-neutral output {oid}")


def generate(graph, factory, donor):
    order, ids, values = validate(graph)
    source = Device(factory)
    original = source.audit()
    ek1 = Device(donor)
    templates = ek1.audit()
    require(digest(factory[XML]) == FACTORY_XML and digest(donor[XML]) == EK1_XML, "expected the reference factory and EK1 profiles")
    require(len(source.board) == 35 and source.unit == 1 and len(source.mapping) == 130,
            "factory I/O or Modbus profile differs")
    require(not set(ids.values()).intersection(source.objects), "object allocation collision")
    name = graph["name"]
    neutral_outputs(source, initialize=True)
    source.objects[PROGRAM].one(77).rows = [(0, [name.encode()])]
    files = {path: raw for path, raw in source.regenerate().items()
             if not path.startswith(("primitivetypes/", "logs/", "objects/BindingApplication/"))}
    root = ET.Element("applications")
    ET.SubElement(root, "number_of_applications").text = "1"
    app = ET.SubElement(root, "application", name=name, priority="0", execution_interval="1000",
                        number_of_primitives=str(len(order)))
    av, soft = ek1.objects.get(9240584), ek1.objects.get(549781688)
    require(isinstance(soft, Record) and soft.kind == SOFT and soft.datatype == 8,
            "missing real-valued Add output")
    files["objects/basicobjects/processobjects/" + AV] = b"".join(
        variable(av, ids[key], f"{name}.{key}".encode(), values[key]) for key in sorted(graph["variables"]))
    outputs = []
    for key, op, left, right in order:
        _, template, expected = OPERATIONS[op]
        lib = f"primitivetypes/libOumanComponents.{op}.so"
        require(template in ek1.blocks and digest(donor.get(lib, b"")) == expected,
                f"missing or incompatible donor for {op}")
        files[lib] = donor[lib]
        block = copy.deepcopy(ek1.blocks[template])
        require([p.get("name") for p in block] == ["A", *[f"B{i}" for i in range(1, 9)], "Output"]
                and [p.get("type") for p in block] == ["0"] * 9 + ["1"]
                and block.get("filename") == f"libOumanComponents.{op}", f"unknown signature for {op}")
        block.set("name", f"{name}.{key}")
        for pin, ref in zip(block, [left, right] + [None] * 7 + [key], strict=True):
            pin.set("object_id", str(ids[ref]) if ref else "0")
            pin.set("property_id", "85" if ref else "0")
        app.append(block)
        outputs.append(Record(SOFT, ids[key], f"{name}.{key}.Output".encode(), soft.raw).encode())
    files[f"objects/{name}/objects/{SOFT}"] = b"".join(outputs)
    files[XML] = xml_bytes(root)
    result = Device(files)
    neutral_outputs(result, initialize=False)
    require(result.mapping == source.mapping and result.board == source.board and
            not set(ids.values()).intersection(r[0] for r in result.mapping), "external mapping changed")
    for label, port, direction, oid, prop, index in result.pins:
        require(oid == 0 or oid in ids.values(), f"external reference in {label}.{port}")
        if oid:
            require(result.objects[oid].datatype == 8 and prop == 85 and index == 0xffffffff,
                    f"wrong data type or property on {label}.{port}")
            require((oid >= SOFT_START if direction == 1 else direction == 0),
                    f"bad direction on {label}.{port}")
    return files, dict(application=name, ids=ids, simulated=values, physical_pins=0,
                       factory=original, donor=templates, generated=result.audit())


def build(graph, factory_dir, donor_dir, output):
    files, report = generate(graph, read_files(factory_dir)[0], read_files(donor_dir)[0])
    output = Path(output)
    output.mkdir(mode=0o700, parents=True)
    root = output / "Device"
    for path, data in files.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    for path in model.application_dirs([graph["name"]]):
        (root / path).mkdir(parents=True, exist_ok=True)
    require(read_files(root)[0] == files, "failed to read back generated files")
    report["graph"] = graph
    (output / "build.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def unique_keys(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON key")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    audit = commands.add_parser("audit")
    audit.add_argument("device")
    audit.add_argument("--catalog", action="store_true", help="include object descriptors and references")
    commands.add_parser("simulate").add_argument("graph")
    compile_cmd = commands.add_parser("compile")
    for arg in ("graph", "factory", "ek1", "output"):
        compile_cmd.add_argument(arg)
    args = parser.parse_args()
    try:
        if args.action == "audit":
            device = Device(read_files(args.device)[0])
            report = device.audit()
            if args.catalog:
                report["catalog"] = device.catalog()
        else:
            graph = json.loads(Path(args.graph).read_text(), object_pairs_hook=unique_keys)
            if args.action == "simulate":
                _, ids, values = validate(graph)
                report = dict(ids=ids, simulated=values)
            else:
                report = build(graph, args.factory, args.ek1, args.output)
        print(json.dumps(report, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
