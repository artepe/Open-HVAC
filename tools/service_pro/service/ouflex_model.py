"""Lossless reader for the observed 1.8.6 Device application profile. No transport."""

import hashlib
import re
import struct
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

XML = "configurations/applications.xml"
BOARD = "configurations/ioextensionbus/BaseCard.txt"
MAP = "configurations/mbslave/mbs_tcp.txt"
UNIT = 592248832
AV = "OBJECT_ANALOG_VALUE.bin"
BV = "OBJECT_BINARY_VALUE.bin"
SOFT = "OBJECT_SOFTPOINT.bin"
LAYOUT = {AV: (1276, 2), BV: (1278, 5), SOFT: (280, 131)}
FOLDERS = ("configurations", "objects", "primitivetypes", "logs")


def application_dirs(names):
    dirs = set(FOLDERS) | {"objects/deviceobject"}
    dirs.update(f"objects/{safe_name(name)}/{category}" for name in names
                for category in ("objects", "alarmobjects", "shadowobjects/realobjects"))
    dirs.update(f"objects/basicobjects/{category}" for category in
                ("alarmobjects", "configurationobjects/first", "fileobjects", "processobjects",
                 "programobjects", "shadowobjects/realobjects"))
    return dirs


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(files):
    return {path: digest(data) for path, data in sorted(files.items())}


def safe_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", name),
            f"invalid Device name {name!r}")
    return name


def read_files(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "expected a local Device directory")
    files, dirs, ignored = {}, set(FOLDERS), set()
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if rel.parts[0] not in FOLDERS:
            ignored.add(rel.parts[0])
        elif any(part.startswith(".") for part in rel.parts):
            ignored.add(rel.as_posix())
        else:
            safe_name(path.name)
            require(not path.is_symlink(), f"symbolic link in {rel}")
            if path.is_dir():
                dirs.add(rel.as_posix())
            else:
                require(path.is_file(), f"not a regular file {rel}")
                files[rel.as_posix()] = path.read_bytes()
    return files, dirs, ignored


@dataclass
class Property:
    number: int
    tag: str
    extent: int
    rows: list  # (index, [raw values]) in file order. Do not collapse repeated headers.


@dataclass
class TextObject:
    properties: list
    newline: bytes
    tail: bool

    @classmethod
    def parse(cls, raw):
        properties = []
        current = None
        for line in raw.splitlines():
            header = re.fullmatch(rb"!(\d+)~([A-Z0-9]):(-?\d+);", line)
            index = re.fullmatch(rb"\{(\d+);", line)
            if header:
                number, tag, extent = header.groups()
                current = Property(int(number), tag.decode(), int(extent), [])
                properties.append(current)
            elif current and index:
                current.rows.append((int(index[1]), []))
            elif current and current.rows and line.startswith(b"#") and line.endswith(b";"):
                current.rows[-1][1].append(line[1:-1])
            else:
                raise ValueError("invalid object property, index or value")
        return cls(properties, b"\r\n" if b"\r\n" in raw else b"\n", raw.endswith(b"\n"))

    def encode(self):
        lines = []
        for prop in self.properties:
            lines.append(f"!{prop.number}~{prop.tag}:{prop.extent};".encode())
            for index, values in prop.rows:
                lines.append(f"{{{index};".encode())
                lines.extend(b"#" + value + b";" for value in values)
        return self.newline.join(lines) + (self.newline if self.tail else b"")

    def one(self, number):
        props = [p for p in self.properties if p.number == number]
        require(len(props) == 1, f"expected one property {number}")
        return props[0]

    def scalar(self, number):
        rows = self.one(number).rows
        require(len(rows) == 1 and rows[0][0] == 0 and len(rows[0][1]) == 1, f"bad scalar {number}")
        return rows[0][1][0]

    @property
    def oid(self):
        return int(self.scalar(75))

    @property
    def name(self):
        return self.scalar(77)


@dataclass
class Record:
    kind: str
    oid: int
    name: bytes
    raw: bytes

    @classmethod
    def decode(cls, kind, raw):
        size, expected = LAYOUT[kind]
        require(len(raw) == size, f"truncated {kind}")
        oid = struct.unpack_from("<I", raw)[0]
        require(oid >> 22 == expected == struct.unpack_from("<I", raw, 132)[0], f"wrong class in {kind}")
        return cls(kind, oid, raw[4:132].partition(b"\0")[0], raw)

    def encode(self):
        require(0 < len(self.name) < 128 and b"\0" not in self.name, "invalid binary object name")
        data = bytearray(self.raw)
        struct.pack_into("<I", data, 0, self.oid)
        if data[4:132].partition(b"\0")[0] != self.name:
            data[4:132] = self.name.ljust(128, b"\0")
        return bytes(data)

    @property
    def value(self):
        if self.kind == SOFT:
            return None
        return struct.unpack_from("<f" if self.kind == AV else "<B", self.raw, 286)[0]

    @property
    def datatype(self):
        if self.kind == SOFT:
            return struct.unpack_from("<H", self.raw, 146)[0]
        return 8 if self.kind == AV else 29

    @property
    def stored_word(self):
        require(self.kind == SOFT, "expected a softpoint")
        return struct.unpack_from("<i", self.raw, 276)[0]

    @property
    def stored_scalar(self):
        """On-disk value, which can differ from the runtime property."""
        if self.kind != SOFT:
            return self.value
        if self.datatype == 8:
            return self.stored_word / 100
        if self.datatype == 29:
            return self.stored_word
        return None

    @property
    def stored_text(self):
        require(self.kind == SOFT and self.datatype == 10, "expected a text softpoint")
        return self.raw[148:276].partition(b"\0")[0]

    @classmethod
    def softpoint(cls, oid, name, datatype, value, *, field140=0, field142=255):
        """Reconstruct only the observed layouts. Preserve unknown flag words explicitly."""
        require(type(oid) is int and oid >> 22 == 131, "wrong softpoint ID class")
        require(isinstance(name, bytes) and 0 < len(name) < 128 and b"\0" not in name, "bad softpoint name")
        require(type(datatype) is int and datatype in (8, 29, 10), "unsupported softpoint type")
        require(type(field140) is int and type(field142) is int and
                ((field140 in (0, 1) and field142 == 255 and (datatype != 10 or field140 == 0))
                 or (field140 == 1 and field142 in (8, 12) and datatype == 8)), "unknown softpoint flags")
        data = bytearray(LAYOUT[SOFT][0])
        struct.pack_into("<I128sI", data, 0, oid, name, 131)
        struct.pack_into("<4H", data, 140, field140, field142, 5, datatype)
        if datatype == 8:
            require(type(value) in (int, float) and -21474836.48 <= value <= 21474836.47,
                    "softpoint outside signed hundredths")
            hundredths = Decimal(str(value)) * 100
            require(hundredths == int(hundredths), "softpoint constants need at most two decimal places")
            struct.pack_into("<i", data, 276, int(hundredths))
        elif datatype == 29:
            require(type(value) is int and value in (0, 1), "expected a binary softpoint")
            struct.pack_into("<i", data, 276, value)
        else:
            require(isinstance(value, bytes) and len(value) < 128 and b"\0" not in value, "bad text softpoint")
            data[148:148 + len(value)] = value
        return cls.decode(SOFT, bytes(data))

    def reconstruct_softpoint(self):
        """Build a fresh record from decoded fields for comparison with the lossless path."""
        require(self.kind == SOFT, "expected a softpoint")
        first, second = struct.unpack_from("<HH", self.raw, 140)
        value = self.stored_text if self.datatype == 10 else self.stored_scalar
        return self.softpoint(self.oid, self.name, self.datatype, value, field140=first, field142=second)

    def priorities(self):
        require(self.kind != SOFT, "softpoint has no stored priority table")
        start = 298 if self.kind == AV else 287
        return [struct.unpack_from("<I8s", self.raw, start + i * 12) for i in range(16)]


def unpack_objects(path, data):
    kind = path.split("/")[-1]
    if kind in LAYOUT:
        size, _ = LAYOUT[kind]
        require(data and len(data) % size == 0, f"partial or empty table {path}")
        return [Record.decode(kind, data[i:i+size]) for i in range(0, len(data), size)]
    obj = TextObject.parse(data)
    require(kind == f"Object{obj.oid}" or (path == "objects/deviceobject/deviceobject" and obj.oid >> 22 == 8),
            f"object id mismatch in {path}")
    declared = int(obj.scalar(79))
    require(declared == obj.oid >> 22 or (obj.oid in (UNIT, 596443136) and declared == 140),
            f"object class mismatch in {path}")
    return [obj]


def xml_bytes(root):
    ET.indent(root, space="  ")
    return b'<?xml version="1.0"?>\r\n' + ET.tostring(root, encoding="utf-8").replace(b"\n", b"\r\n")


def table(files, path, width):
    lines = [line.rstrip(b";").split(b";") for line in files.get(path, b"").splitlines()
             if line and not line.startswith(b"#")]
    require(lines and lines[0][0] == b"Header", f"missing header in {path}")
    header, *rows = lines
    column = 1 if path == MAP else 2
    require(len(header) > column and int(header[column]) == len(rows), f"row count mismatch in {path}")
    require(all(len(row) == width for row in rows), f"column mismatch in {path}")
    return [tuple(map(int, row)) for row in rows]


def compare_maps(before, after):
    old, new = Counter(before.mapping), Counter(after.mapping)
    return dict(unit_before=before.unit, unit_after=after.unit,
                removed=sorted((old - new).elements()), added=sorted((new - old).elements()),
                sha256_before=digest(before.files[MAP]), sha256_after=digest(after.files[MAP]))


class Device:
    """Parse local application folders, index all object IDs and check known dependencies."""

    def __init__(self, files):
        self.files = files
        self.tables, self.objects = {}, {}
        for path, data in files.items():
            if path.startswith("objects/"):
                entries = self.tables[path] = unpack_objects(path, data)
                for obj in entries:
                    require(0 < obj.oid <= 0xffffffff and obj.oid not in self.objects,
                            f"invalid or duplicate object {obj.oid}")
                    self.objects[obj.oid] = obj
        require(UNIT in self.objects, "missing Modbus configuration")
        self.unit = int(self.objects[UNIT].scalar(677))
        require(1 <= self.unit <= 247, "unsupported Modbus slave ID")
        self.board = table(files, BOARD, 19)
        self.mapping = table(files, MAP, 11)
        for bus in ("modbus", "modbus2"):
            path = f"configurations/{bus}/DUMMY.txt"
            require(not table(files, path, 19), f"unsupported bus {bus}")
        for row in self.board:
            require(row[0] in self.objects, f"missing I/O object {row[0]}")
        for row in self.mapping:
            require(row[0] in self.objects or (row[0] == 0 and row[8] in (632, 688)),
                    f"missing Modbus object {row[0]}")
        try:
            self.root = ET.fromstring(files.get(XML, b""))
        except ET.ParseError as error:
            raise ValueError(f"invalid applications.xml {error}") from None
        self.check_graph()
        refs = {app.get("name") for app in self.root.findall("application")} | {"basicobjects", "deviceobject"}
        for path in self.tables:
            require(path.split("/")[1] in refs, f"orphan object group {path}")
        programs = Counter(obj.name for obj in self.objects.values() if obj.oid >> 22 == 16)
        require(programs == Counter(app.get("name").encode() for app in self.root.findall("application")),
                "program objects do not match application names")
        for _, _, _, oid, prop, _ in self.pins:
            if oid:
                self.check_property(oid, prop)
        for row in self.mapping:
            if row[0]:
                self.check_property(row[0], row[8])

    def check_property(self, oid, prop):
        obj = self.objects[oid]
        if isinstance(obj, Record):
            known = {85} if obj.kind == SOFT else {85, 87}
        else:
            known = {p.number for p in obj.properties}
            # Runtime properties referenced by the two original projects but absent on disk.
            known.update({1: {661}, 4: {661}, 9: {619, 620, 632, 100000},
                          8: {56, 57, 616, 629, 631, *range(671, 676)}}.get(oid >> 22, set()))
        require(prop in known, f"unknown property {oid}/{prop}")

    def check_graph(self):
        apps = self.root.findall("application")
        require(self.root.tag == "applications" and apps
                and self.root.findtext("number_of_applications") == str(len(apps))
                and len(self.root) == len(apps) + 1, "invalid application list")
        self.pins = []
        self.blocks = {}
        names = set()
        for app in apps:
            name = safe_name(app.get("name"))
            require(name not in names and int(app.get("execution_interval", "0")) > 0
                    and app.get("number_of_primitives") == str(len(app)), f"invalid group {name}")
            names.add(name)
            for block in app:
                label = safe_name(block.get("name"))
                lib = "primitivetypes/" + safe_name(block.get("filename")) + ".so"
                data = self.files.get(lib, b"")
                require(data.startswith(b"\x7fELF\x01\x01") and data[18:20] == b"\x28\x00",
                        f"missing or incompatible ARM library {lib}")
                require(block.tag == "primitive" and label not in self.blocks and
                        block.get("number_of_pins") == str(len(block)), f"invalid block {label}")
                self.blocks[label] = block
                for pin in block:
                    oid, prop, kind, index = (int(pin.get(k, "-1")) for k in
                                              ("object_id", "property_id", "type", "arrayindex"))
                    require(pin.tag == "pin" and pin.get("name") and kind in (0, 1, 2, 4)
                            and 0 <= prop <= 0xffffffff and 0 <= index <= 0xffffffff
                            and (oid in self.objects or (oid == 0 and prop == 0)),
                            f"bad reference in {label} to {oid}/{prop}")
                    self.pins.append((label, pin.get("name"), kind, oid, prop, index))

    def catalog(self):
        """Describe structure and references without exporting arbitrary property payloads."""
        objects = []
        for path, records in sorted(self.tables.items()):
            for index, obj in enumerate(records):
                item = dict(path=path, id=obj.oid, object_class=obj.oid >> 22,
                            instance=obj.oid & 0x3fffff, name=obj.name.decode("utf-8", "replace"))
                if isinstance(obj, Record):
                    size = LAYOUT[obj.kind][0]
                    item.update(offset=index * size, size=size, datatype=obj.datatype,
                                field140=struct.unpack_from("<H", obj.raw, 140)[0],
                                field142=struct.unpack_from("<H", obj.raw, 142)[0],
                                access_level=struct.unpack_from("<H", obj.raw, 144)[0])
                    if obj.kind == SOFT:
                        item.update(storage="hundredths" if obj.datatype == 8 else
                                    "integer" if obj.datatype == 29 else "opaque")
                    elif obj.kind == AV:
                        item.update(unit=struct.unpack_from("<H", obj.raw, 499)[0])
                else:
                    item["properties"] = [
                        dict(id=p.number, tag=p.tag, extent=p.extent, rows=[(i, len(v)) for i, v in p.rows])
                        for p in obj.properties]
                objects.append(item)
        return dict(objects=objects, programs=[dict(app.attrib) for app in self.root.findall("application")],
                    blocks=[dict(block.attrib) for block in self.blocks.values()],
                    pins=[dict(block=b, name=p, type=t, object=oid, property=prop, index=index)
                          for b, p, t, oid, prop, index in self.pins],
                    board=self.board, mapping=self.mapping, unit=self.unit)

    def check_softpoints(self):
        """Compare every byte to a fresh field-based encoding, including padding."""
        counts = Counter()
        tables = 0
        for path, rows in self.tables.items():
            if not path.endswith("/" + SOFT):
                continue
            tables += 1
            for index, row in enumerate(rows):
                require(row.reconstruct_softpoint().raw == row.raw,
                        f"softpoint reconstruction mismatch in {path} record {index}")
                counts[row.datatype] += 1
        return dict(tables=tables, records=sum(counts.values()), types=dict(counts))

    def regenerate(self):
        files = dict(self.files)
        files[XML] = xml_bytes(self.root)
        for path, objects in self.tables.items():
            files[path] = b"".join(obj.encode() for obj in objects)
        return files

    def audit(self):
        rebuilt = self.regenerate()
        changed = sorted(path for path in self.files if rebuilt[path] != self.files[path])
        require(not changed, f"lossless comparison failed for {changed}")
        return dict(files=len(self.files), hashes=manifest(rebuilt), objects=len(self.objects),
                    applications=len(self.root.findall("application")), blocks=len(self.blocks),
                    pins=len(self.pins), io=len(self.board), registers=len(self.mapping), unit=self.unit)
