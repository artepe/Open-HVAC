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
# Where the controller's own object code finds each field of a value record: offset and format.
COMMON = dict(oid=(0, "I"), name=(4, "128s"), object_class=(132, "H"), field517=(134, "H"), field518=(136, "I"),
              persistent=(140, "H"), writer=(142, "H"), access=(144, "H"), description=(158, "128s"))
FIELDS = {
    AV: dict(COMMON, value=(286, "f"), maximum=(290, "f"), minimum=(294, "f"), priorities=(298, "192s"),
             status=(490, "B"), reliability=(491, "B"), out_of_service=(492, "B"), default=(493, "f"),
             event_state=(497, "B"), unit=(499, "H"), increment=(501, "f"), service_access=(505, "H"),
             text_count=(507, "B"), texts=(508, "640s"), code=(1148, "128s")),
    BV: dict(COMMON, value=(286, "B"), priorities=(287, "192s"), status=(479, "B"), reliability=(480, "B"),
             out_of_service=(481, "B"), default=(482, "B"), event_state=(483, "B"), field497=(497, "B"),
             field506=(506, "B"), service_access=(507, "H"), text_count=(509, "B"), texts=(510, "640s"),
             code=(1150, "128s")),
}
# Memory addresses and timers that the controller saves with a record and never uses again.
RESIDUE = {AV: set(range(146, 158)), BV: {*range(146, 158), *range(484, 497), *range(498, 506)}, SOFT: set()}
NO_WRITER = 255  # record word 142 (property 560) before any part of the controller has written the point
OUT_OF_SERVICE = 16  # status flag of a setting: a stored value and not the result of a program
UNITS = {"°C": 62, "min": 72, "s": 73, "%": 98, "bar": 55, "": 95}
FOLDERS = ("configurations", "objects", "primitivetypes", "logs")
# Text objects: the properties of each class in file order, as number, type letter and default value.
# A number after the letter is a fixed count of rows and * is a list. A value with ? is a pair of its type
# letter and content, or None when it is missing.
SHARED = "75N 77I 79O 517A 518C 553A 560A=255 586I* 654I* "
CLASSES = {
    0: SHARED + "28I 31I 660I 36O 103O 81P 118B 117O=95 69G 65G 106G 22G 567G 568G=1 85G 28I 665O 667G 669G",
    1: SHARED + "87Q16 28I 111K8 31I 660I 36O 103O 81P 104G 117O=95 69G 65G 106G 22G 85G",
    3: SHARED + "85O 28I 31I 660I 36O 103O 81P 46I 4I 84O",
    4: SHARED + "87Q16 28I 31I 660I 111K8 36O 103O 81P 46I 4I 84O 66C 67C 104O 85O",
    9: SHARED + "28I 37O=65 72O 83W 78T 36O 35K8=255 0K8=255 17B 130L3 538A=1 617A 539A 540A 541C 613C=1 618C 635O=1 "
                "638C 640O 639O=1 660I",
    16: SHARED + "92O 90O=2 111K8 81P 28I=PR 561B=65535 563B",
    17: SHARED + "85O? 28I 32S 604X7 588X7 543Y* 174O? 54T* 593F 88A=1 111K8 103O 81P 535A",
    29: SHARED + "28I 207I 208O 211Z* 210I* 566I*",
    128: SHARED + "28I 111K8 525I 526C=9600 527A=8 528O 529A=1 530O 579N",
    132: SHARED + "583A 659A 584A 585I 655I 656I 657I 658I 576C 614C",
    133: SHARED + "521C=4294967295 522A 524C 552I",
    134: SHARED + "28I 111K8 544A6 683I 545I 546A4 547A4 681A4 548A4 549A4 684A 682P 550P 551A4 581A 579N 670P=1",
    135: SHARED + "28I 554C 555I 605I 556I 557I 558B 559A 569B 570A 653A=4",
    136: SHARED + "28I 564A3 565C* 587I2 589I 590I 609A 608I",
    137: SHARED + "28I 572A=205 573A 64A 63A 574A 575A 577B=47808 578C 581A 554C",
    138: SHARED + "85O 111K8 54Z* 582A=1",
    140: SHARED + "28I 594A 599A 595A 581A 554C 596I* 597C* 598A* 611A=3 610B 680B=3000",
    141: SHARED + "28I 649B 650B 651B 647B 648B 652B 676B 677A=1 581A 646A4",
    142: SHARED + "28I 546A4 581A 689A",
}
DECLARED = {141: 140, 142: 140}  # classes whose objects name another class in property 79
DRAFT = b"Draft"  # name of the device object in an application that lacks the controller's own settings
PROPERTIES = dict(
    usage=518, persistent=553, writer=560, texts=586, description=28, device_type=31, code=660, event_state=36,
    reliability=103, out_of_service=81, update_interval=118, unit=117, minimum=69, maximum=65, resolution=106,
    increment=22, offset=567, gain=568, value=85, fault_alarm=665, high_fault=667, low_fault=669, priorities=87,
    status=111, default=104, inactive_text=46, active_text=4, polarity=84, minimum_off=66, minimum_on=67,
    condition=83, source=78, event_times=130, priority=538, category=617, alarm_group=613, in_use=635, shown_object=638,
    period=32, week=604, special_days=588, exceptions=543, schedule_default=174, targets=54, items=211,
    labels=210, formats=566, enabled=581, serial_port=554, port=525, speed=526, parity=528, owner=579, address=546)
PLAIN = "PABCDEFKNO"  # type letters of whole numbers
OUTPUT_ROWS = {1: ("2", "0.0000"), 4: ("1", "0")}  # the last entry of the priority table of an unused output
EMPTY_ROWS = {"Q": ("0",), "L": ("0",) * 13, "X": ("0",), "W": ("255",), "T": ("0",) * 4,
              "S": ("65535", "255", "255", "255") * 2}
ALL_INDEXES = 0xFFFFFFFF


def reference(oid, prop=85):
    """A property of another object, in the form of the reference types T and Z."""
    return 106, oid, prop, ALL_INDEXES


def changes(*entries, letter="A"):
    """One day of a schedule: the hour, minute and new value of each change, as a row of `week` or `special_days`."""
    require(all(0 <= hour < 24 and 0 <= minute < 60 for hour, minute, _ in entries), "wrong time of day")
    return len(entries), *(item for hour, minute, value in sorted(entries) for item in (hour, minute, 0, 0, letter, value))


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


def encode_value(tag, value):
    """One value line of a text object."""
    if isinstance(value, bytes):
        data = value
    elif tag == "G":
        data = b"%.4f" % float(value)
    elif tag in PLAIN:
        require(int(value) == float(value), "expected a whole number")
        data = b"%d" % int(value)
    else:
        data = str(value).encode("utf-8")
    require(not set(data) & set(b";\r\n\0"), "a text cannot contain a semicolon or a line break")
    return data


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

    @classmethod
    def build(cls, oid, name, numbered=None, **values):
        """A new object from named values, or values by property number in `numbered`.

        The other properties get the defaults of a fresh object.
        """
        kind = oid >> 22
        require(kind in CLASSES, f"no layout for object class {kind}")
        require(values.keys() <= PROPERTIES.keys(), f"unknown properties {sorted(values.keys() - PROPERTIES.keys())}")
        given = {PROPERTIES[key]: value for key, value in values.items()} | dict(numbered or {})
        given |= {75: oid, 77: name, 79: DECLARED.get(kind, kind)}
        properties, seen = [], set()
        for item in CLASSES[kind].split():
            number, tag, form, default = re.fullmatch(r"(\d+)([A-Z])(\d*|[*?])(?:=(.*))?", item).groups()
            number = int(number)
            seen.add(number)
            value = given.get(number)
            if form == "?":
                if value is None:
                    properties.append(Property(number, "0", 0, []))
                    continue
                tag, value = value
            single = form in ("", "?") or tag == "K"
            if single:
                items = [value if value is not None else default if default else
                         "" if tag == "I" else EMPTY_ROWS.get(tag, 0)]
            else:
                items = list(value or ()) if form == "*" else list(value or [EMPTY_ROWS.get(tag, 0)] * int(form))
                if number == 87 and not value:
                    items[15] = OUTPUT_ROWS[kind]
                require(form == "*" or len(items) == int(form), f"property {number} needs {form} rows")
            rows = [(i, [encode_value(tag, v) for v in item] if isinstance(item, tuple) else [encode_value(tag, item)])
                    for i, item in enumerate(items)]
            extent = (0 if tag != "K" else int(form)) if single else len(rows) or -1
            properties.append(Property(number, tag, extent, rows))
        require(given.keys() <= seen, f"object class {kind} has no property {sorted(given.keys() - seen)}")
        return cls(properties, b"\r\n", True)

    def fields(self, *, every=False):
        """The named values of this object, as build() takes them. With `every`, all values by number."""
        known, names, result = CLASSES[self.oid >> 22], {n: key for key, n in PROPERTIES.items()}, {}
        for p in self.properties:
            if p.number not in names and not every:
                continue
            if f" {p.number}O?" in known:
                value = (p.tag, p.rows[0][1][0]) if p.rows else None
            elif p.extent == 0 or p.tag == "K":
                value = tuple(p.rows[0][1]) if p.tag in EMPTY_ROWS else p.rows[0][1][0]
            else:
                value = [tuple(row) if p.tag in EMPTY_ROWS or p.tag in "YZ" else row[0] for _, row in p.rows]
            result[p.number if every else names[p.number]] = value
        return result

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

    @property
    def starts(self):
        """How many times the control program has started with this device object.

        Each start adds a number to the beginning of property 154: N, …, 2, 1, 4294967295.
        """
        numbers = [int(row[0]) for _, row in self.one(154).rows]
        require(numbers == [*range(len(numbers) - 1, 0, -1), ALL_INDEXES], "unknown list of starts")
        return len(numbers) - 1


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

    @classmethod
    def build(cls, kind, **values):
        """Pack a value record from its fields. Everything that is not given is zero."""
        layout, data = FIELDS[kind], bytearray(LAYOUT[kind][0])
        require(values.keys() <= layout.keys(), f"unknown fields {sorted(values.keys() - layout.keys())}")
        for key, value in values.items():
            offset, code = layout[key]
            size = struct.calcsize(code)
            if key == "texts":
                # The controller leaves the address of an empty text undefined and reads it on the next save.
                require(1 <= len(value) <= 5 and all(value), "a value needs one to five display texts, none empty")
                require(values.get("text_count", len(value)) == len(value), "wrong number of display texts")
                require(all(len(text) < 128 and b"\0" not in text for text in value), "display text too long")
                struct.pack_into("<B", data, layout["text_count"][0], len(value))
                value = b"".join(text.ljust(128, b"\0") for text in value)
            elif isinstance(value, bytes) and key != "priorities":
                require(len(value) < size and b"\0" not in value, f"{key} is too long")
            struct.pack_into("<" + code, data, offset, value)
        return cls.decode(kind, bytes(data))

    @classmethod
    def setting(cls, oid, name, value, text, *, unit="", minimum=0, maximum=100, increment=0.5, code=b"", access=5,
                service_access=3, calculated=False):
        """A user setting that the controller keeps over a restart: analog for ID class 2, binary for class 5.

        A `calculated` value comes from a program instead and is not kept.
        """
        kind = {2: AV, 5: BV}.get(oid >> 22) if type(oid) is int else None
        require(kind and 0 < len(name) and text, "a setting needs a value class ID, a name and a display text")
        kept = int(not calculated)
        shared = dict(oid=oid, name=name, object_class=oid >> 22, persistent=kept, writer=NO_WRITER, access=access,
                      status=OUT_OF_SERVICE * kept, out_of_service=kept, service_access=service_access, texts=[text],
                      code=code or name)
        if kind == BV:
            require(value in (0, 1), "expected a binary setting")
            slot = struct.pack("<IB7x", 1, value)
            return cls.build(kind, **shared, value=int(value), priorities=bytes(180) + slot, field497=1, field506=1)
        require(type(value) in (int, float) and minimum <= value <= maximum, f"{name.decode()} is outside its limits")
        require(unit in UNITS, f"unknown unit {unit}")
        slot = struct.pack("<If4x", 2, value)
        return cls.build(kind, **shared, value=value, priorities=bytes(180) + slot, minimum=minimum, maximum=maximum,
                         unit=UNITS[unit], increment=increment)

    def fields(self):
        """All named fields of a value record. Texts end at their first zero byte."""
        result = {}
        for key, (offset, code) in FIELDS[self.kind].items():
            value, = struct.unpack_from("<" + code, self.raw, offset)
            if key == "texts":
                value = [value[i:i + 128].partition(b"\0")[0] for i in range(0, 640, 128)][:result["text_count"]]
            elif isinstance(value, bytes) and key != "priorities":
                value = value.partition(b"\0")[0]
            result[key] = value
        return result

    def differences(self, raw):
        """Places where other bytes differ from this record, apart from the residue of the controller."""
        require(len(raw) == len(self.raw), "wrong record size")
        return [i for i, (a, b) in enumerate(zip(self.raw, raw)) if a != b and i not in RESIDUE[self.kind]]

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
    number = obj.oid >> 22
    require(int(obj.scalar(79)) in (number, DECLARED.get(number)), f"object class mismatch in {path}")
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

    def __init__(self, files, *, libraries=True):
        """With `libraries` off, the function block libraries can still be missing from the files."""
        self.files, self.libraries = files, libraries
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
                require(data.startswith(b"\x7fELF\x01\x01") and data[18:20] == b"\x28\x00"
                        or not self.libraries and not data, f"missing or incompatible ARM library {lib}")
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

    def check_values(self):
        """Build every analog and binary value again from its named fields and compare the bytes."""
        counts = Counter()
        for obj in self.objects.values():
            if isinstance(obj, Record) and obj.kind != SOFT:
                changed = obj.differences(Record.build(obj.kind, **obj.fields()).raw)
                require(not changed, f"record {obj.oid} has unknown content at {changed[:5]}")
                counts[obj.kind] += 1
        return dict(counts)

    def empty_texts(self):
        """Values with an empty text in their list of display texts.

        The controller's object code leaves the address of such a text undefined when it loads the value and
        reads from it when it stores the value again, so a write can stop the control program.
        """
        return {obj.oid for obj in self.objects.values()
                if isinstance(obj, Record) and obj.kind != SOFT and not all(obj.fields()["texts"])}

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
