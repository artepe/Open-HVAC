"""Offline inspection and editing of application XML, plus object cataloguing."""
from collections import defaultdict
import re
import struct
from xml.etree import ElementTree as ET

from .backup import APP, RECORDS
from .menu import parse, scalar, rows


def xml(data):
    if b"<!DOCTYPE" in data.upper() or b"\0" in data:
        raise ValueError("unsupported XML")
    return ET.fromstring(data)


def applications(data):
    root = xml(data)
    if root.tag != "applications" or len(root.findall("application")) != int(
            root.findtext("number_of_applications")):
        raise ValueError("application count mismatch")
    for app in root.findall("application"):
        primitives = app.findall("primitive")
        if len(primitives) != int(app.attrib["number_of_primitives"]):
            raise ValueError("primitive count mismatch")
        for block in primitives:
            pins = block.findall("pin")
            if len(pins) != int(block.attrib["number_of_pins"]):
                raise ValueError("pin count mismatch")
            for pin in pins:
                for key in ("object_id", "property_id", "arrayindex"):
                    if not 0 <= int(pin.attrib[key]) <= 0xffffffff:
                        raise ValueError("pin outside range")
    return root


def rebind(data, block, pin, old, target):
    """Draft only. Require an existing target with the same property and object class."""
    root = applications(data)
    chosen, = [p for b in root.iter("primitive") if b.get("name") == block
               for p in b.findall("pin") if p.get("name") == pin]
    if not old or not target or old >> 22 != target >> 22 or int(chosen.get("object_id")) != old:
        raise ValueError("incompatible pin or stale source")
    if not any(int(p.get("object_id")) == target and all(
            p.get(k) == chosen.get(k) for k in ("property_id", "arrayindex", "type"))
            for p in root.iter("pin")):
        raise ValueError("target lacks matching reference")
    chosen.set("object_id", str(target))
    result = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    applications(result)
    return result


def records(data, name):
    stride, expected = RECORDS[name]
    if not data or len(data) % stride:
        raise ValueError("unexpected record size")
    for offset in range(0, len(data), stride):
        obj, = struct.unpack_from("<I", data, offset)
        label, sep, _ = data[offset + 4:offset + 132].partition(b"\0")
        if obj >> 22 != expected or not sep:
            raise ValueError("record class or name mismatch")
        yield obj, label.decode("utf8")


def catalog(files, inventory=()):
    objects, menus, problems = {}, {}, {}
    refs = defaultdict(set)
    blocks = []
    for path in inventory:
        match = re.search(r"/Object(\d+)$", path)
        if match:
            objects[int(match[1])] = dict(source="directory")
    for path, data in files.items():
        name = path.rsplit("/", 1)[-1]
        if name in RECORDS:
            for obj, label in records(data, name):
                if obj in objects:
                    raise ValueError("duplicate packed object")
                objects[obj] = dict(source="record", name=label)
        elif re.fullmatch(r"Object\d+", name):
            obj = int(name[6:])
            try:
                # The two observed alarm lists include raw A3 separators among UTF-8 bytes.
                if b"#AlarmHistory;" in data or b"#ActiveAlarms;" in data:
                    data = data.decode("utf8", "surrogateescape").replace("\udca3", "|").encode()
                props = parse(data)
                if int(scalar(props, 75)) != obj:
                    raise ValueError("object ID mismatch")
                objects[obj] = dict(source="text", name=scalar(props, 77),
                                    properties=sorted(props))
                if obj >> 22 == 29 and 210 in props and props[210][0]["count"] > 0:
                    menus[obj] = rows(props)
            except (ValueError, KeyError) as err:
                problems[name] = str(err)
    root = applications(files[APP])
    for app in root.findall("application"):
        for b in app.findall("primitive"):
            pins = []
            for pin in b.findall("pin"):
                obj, prop = int(pin.get("object_id")), int(pin.get("property_id"))
                if obj:
                    refs[obj].add(prop)
                pins.append(dict(name=pin.get("name"), object=obj, property=prop,
                                 index=int(pin.get("arrayindex")), type=pin.get("type")))
            blocks.append(dict(application=app.get("name"), name=b.get("name"),
                               function=b.get("filename"), pins=pins))
    missing = sorted(refs.keys() - objects.keys())
    for obj, properties in refs.items():
        objects.setdefault(obj, dict(source="pin"))["referenced"] = sorted(properties)
    return dict(objects=objects, menus=menus, blocks=blocks, issues=problems,
                summary=dict(applications=len(root.findall("application")), blocks=len(blocks),
                             pins=sum(len(b["pins"]) for b in blocks), referenced=len(refs),
                             objects=len(objects), menus=len(menus), missing=missing))
