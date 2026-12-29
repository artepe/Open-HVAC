"""Read, change and store Ouflex objects with the object code of the user's own controller. Offline.

The controller keeps each object type in a small library with functions to create an object from a file
record, read and write its properties and store it again. This module runs those local files with
ouflex_arm on files that exist in memory only. It shows how the controller itself understands a record.
"""

import argparse
import json
import re
import struct
from contextlib import contextmanager
from datetime import datetime
from difflib import unified_diff
from pathlib import Path

from ouflex_arm import BASE, LIBC, ArmError, Machine, clock_bytes, signed
from ouflex_model import AV, BV, LAYOUT, SOFT, Device, Record, read_files, require

SUPPORT = ("lib/default/libhelper.so", "lib/default/libobjectfilehandler.so", "lib/default/libstdobject.so")
TYPES = {0: "ai", 1: "ao", 2: "av", 3: "bi", 4: "bo", 5: "bv", 9: "enroll", 10: "file", 15: "nc", 16: "program",
         17: "schedule", 29: "sv", 128: "sercfg", 131: "sp", 132: "user", 133: "logcfg", 134: "ethcfg", 135: "sms",
         136: "uiservice", 137: "bacnetcfg", 138: "mplex", 139: "datastorage", 140: "modbuscfg", 141: "mbslavecfg",
         142: "snmpcfg", 155: "tcpipaddr"}
RECORDS = {2: AV, 5: BV, 131: SOFT}
ERRORS = {2: "access denied", 3: "not a list", 4: "missing argument", 5: "file or memory error", 6: "wrong data type",
          7: "index outside the list", 8: "unsupported data type", 10: "value or record outside its range"}
UNCHANGED = 255
# Places in the function table that each type library hands to the controller's main program.
CREATE, DESTROY, READ, WRITE, FROM_FILE, TO_FILE, STORE, FROM_RECORD = 1, 2, 3, 4, 5, 6, 13, 15
RPC = 3  # number that the controller saved as the writer after a write over the property service
GUARD, OLD = b"\xA5" * 16, 0xCD
# Data types that a value structure holds directly, with their struct codes.
SCALARS = {1: "B", 2: "B", 3: "H", 4: "I", 5: "b", 6: "h", 7: "i", 8: "f", 12: "I", 26: "I", 28: "I", 29: "B"}


class Files:
    """The file functions of the C library on a dictionary of bytes."""

    def __init__(self):
        self.content, self.open, self.log = {}, {}, []

    def functions(self):
        table = {name: getattr(self, name) for name in
                 ("fopen", "fclose", "fseek", "ftell", "fread", "fwrite", "fgets", "fgetc", "fputs", "fputc", "feof",
                  "remove", "rename")}
        return {**table, **{f"OSDEP_{name}": function for name, function in table.items()},
                "OSDEP_fgets": self.line}

    @contextmanager
    def handle(self, m, path):
        """An open file for one call of the controller code."""
        handle = self.fopen(m, m.text(path.encode()), m.text(b"r+"))
        try:
            yield handle
        finally:
            self.fclose(m, handle)

    def fopen(self, m, path, mode, *_):
        path, mode = m.string(path).decode("latin-1"), m.string(mode).decode("ascii")
        require(mode[0] in "rwa", f"unknown file mode {mode}")
        if mode[0] == "r" and path not in self.content:
            return 0
        if mode[0] == "w" or path not in self.content:
            self.content[path] = bytearray()
        handle = m.allocate(8)
        self.open[handle] = [path, len(self.content[path]) if mode[0] == "a" else 0, False]
        return handle

    def fclose(self, m, handle, *_):
        del self.open[handle]
        m.release(handle)
        return 0

    def fseek(self, m, handle, offset, origin, *_):
        path, position, _ = self.open[handle]
        self.open[handle][1:] = (0, position, len(self.content[path]))[origin] + signed(offset), False
        return 0

    def ftell(self, m, handle, *_):
        return self.open[handle][1]

    def take(self, handle, size):
        path, position, _ = self.open[handle]
        data = bytes(self.content[path][position:position + size])
        self.open[handle][1:] = position + len(data), len(data) < size
        return data

    def put(self, handle, data):
        path, position, _ = self.open[handle]
        self.content[path][position:position + len(data)] = data
        self.open[handle][1] = position + len(data)
        self.log.append((path, position, len(data)))

    def fread(self, m, target, size, count, handle):
        data = self.take(handle, size * count)
        m.write(target, data)
        return len(data) // size if size else 0

    def fwrite(self, m, source, size, count, handle):
        self.put(handle, m.read(source, size * count))
        return count

    def fgets(self, m, target, size, handle, *_):
        path, position, _ = self.open[handle]
        end = self.content[path].find(b"\n", position) + 1 or len(self.content[path])
        data = self.take(handle, min(size - 1, end - position))
        if not data:
            self.open[handle][2] = True
            return 0
        m.write(target, data + b"\0")
        return target

    def line(self, m, target, size, error, handle):
        """The controller's own form of fgets has a place for an error code before the file."""
        if error:
            m.write(error, bytes(2))
        return self.fgets(m, target, size, handle)

    def fgetc(self, m, handle, *_):
        data = self.take(handle, 1)
        return data[0] if data else -1

    def fputs(self, m, source, handle, *_):
        self.put(handle, m.string(source))
        return 0

    def fputc(self, m, value, handle, *_):
        self.put(handle, bytes([value & 255]))
        return value & 255

    def feof(self, m, handle, *_):
        return int(self.open[handle][2])

    def remove(self, m, path, *_):
        return 0 if self.content.pop(m.string(path).decode("latin-1"), None) is not None else -1

    def rename(self, m, old, new, *_):
        old, new = (m.string(p).decode("latin-1") for p in (old, new))
        if old not in self.content:
            return -1
        self.content[new] = self.content.pop(old)
        return 0


SHAPES = dict(d=r"[+-]?\d+", i=r"[+-]?\d+", u=r"[+-]?\d+", x=r"[0-9a-fA-F]+", s=r"\S+", c=r".",
              f=r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def compare(m, a, b, size, *_):
    a, b = m.read(a, size), m.read(b, size)
    return (a > b) - (a < b)


def compare_text(m, a, b, size, *_):
    a, b = m.string(a)[:size], m.string(b)[:size]
    return (a > b) - (a < b)


def find(m, text, wanted, *_):
    index = (m.string(text) + b"\0").find(bytes([wanted & 255]))
    return text + index if index >= 0 else 0


def scan(m, text, pattern, first, second):
    """sscanf for the plain conversions of the object files."""
    source, count = m.string(text).decode("latin-1"), 0
    targets = iter([first, second, *(m.word(m.registers[13] + 4 * i) for i in range(8))])
    for item in re.finditer(r"%(\*?)(\d*)(hh|h|l|)([a-zA-Z])|(\s+)|([^%\s])", m.string(pattern).decode("latin-1")):
        skip, width, size, kind, blank, literal = item.groups()
        if blank or kind != "c":
            source = source.lstrip()
        if blank:
            continue
        if literal:
            if not source.startswith(literal):
                break
            source = source[1:]
            continue
        require(kind in SHAPES, f"unknown input format %{kind}")
        found = re.match(SHAPES[kind], source[:int(width)] if width else source, re.S)
        if not found:
            break
        source = source[found.end():]
        if skip:
            continue
        target, value = next(targets), found[0]
        if kind == "f":
            data = struct.pack("<d", float(value)) if size == "l" else struct.pack("<f", float(value))
            if size == "l":  # FPA doubles have their most significant word first
                data = data[4:] + data[:4]
        elif kind in "sc":
            data = value.encode("latin-1") + (b"\0" if kind == "s" else b"")
        else:
            number = int(value, 16 if kind == "x" else 10) & 0xFFFFFFFF
            data = number.to_bytes(4, "little")[:{"hh": 1, "h": 2}.get(size, 4)]
        m.write(target, data)
        count += 1
    return count


class ObjectCode:
    """The object libraries of one local firmware folder (it holds lib/default and objecttypes)."""

    def __init__(self, folder, odd="refuse"):
        self.folder, self.files, self.printed, self.blocks = Path(folder), Files(), [], {}
        text = dict(strchr=find, strncmp=compare_text, memcmp=compare, sscanf=scan)
        memory = dict(malloc=self.malloc, free=self.free, OSDEP_MEM_Malloc=self.malloc, OSDEP_MEM_Free=self.free,
                      OSDEP_MEM_Realloc=self.realloc, OSDEP_GetLocalTime=self.local_time, OSDEP_difftime=self.seconds)
        self.now = datetime(2026, 1, 1)
        self.machine = Machine({**LIBC, **text, **memory, **self.files.functions(), "printf": self.printf,
                                "DEBUG_Trace": lambda *_: 0}, odd=odd)
        self.support = {}
        for path in SUPPORT:
            self.support.update(self.machine.load(self.read(path), path).symbols)
        self.kinds = {}

    def malloc(self, m, size, *_):
        """New memory holds old data, as it can on the controller. Guard bytes reveal a write outside it."""
        address = m.allocate(size + 2 * len(GUARD)) + len(GUARD)
        m.write(address - len(GUARD), GUARD + bytes([OLD]) * size + GUARD)
        self.blocks[address] = size
        return address

    def free(self, m, address, *_):
        if address:
            if address not in self.blocks:
                raise ArmError(f"free of an unknown address {address:#x}")
            self.guard(address)
            del self.blocks[address]
            m.release(address - len(GUARD))

    def realloc(self, m, address, size, *_):
        new = self.malloc(m, size)
        if address:
            m.write(new, m.read(address, min(size, self.blocks[address])))
            self.free(m, address)
        return new

    def local_time(self, m, target, *_):
        m.write(target, clock_bytes(self.now))
        return 0

    def seconds(self, m, later, earlier, *_):
        times = []
        for address in (later, earlier):
            hour, minute, second, _, year, month, day = struct.unpack("<4BH2B", m.read(address, 8))
            times.append(datetime(year, month, day, hour, minute, second))
        return int((times[0] - times[1]).total_seconds())

    def guard(self, *addresses):
        m, n = self.machine, len(GUARD)
        for address in addresses or self.blocks:
            if m.read(address - n, n) != GUARD or m.read(address + self.blocks[address], n) != GUARD:
                raise ArmError(f"the controller code wrote outside its memory at {address:#x}")

    def read(self, path):
        file = self.folder / path
        require(file.is_file() and not file.is_symlink(), f"missing controller library {path}")
        return file.read_bytes()

    def printf(self, m, pattern, *_):
        self.printed.append(m.string(pattern).decode("latin-1"))
        return 0

    def function(self, kind, place):
        """One function of an object type, from the table that its library registers."""
        require(kind in TYPES, f"unsupported object type {kind}")
        m = self.machine
        if kind not in self.kinds:
            name = f"lib{TYPES[kind]}object"
            library, out = m.load(self.read(f"objecttypes/{name}.so"), name), m.allocate(8)
            m.libraries.remove(library)  # all type libraries use the same names for some functions
            m.write(out, bytes(4))
            require(m.call(library["RegisterObjectType"], out) & 255 == 0, f"{name} did not register its functions")
            self.kinds[kind] = struct.unpack("<17I", m.read(m.word(out), 68))
            require(self.kinds[kind][0] == kind, f"{name} is for another object class")
        address = self.kinds[kind][place]
        require(address, f"object type {kind} lacks function {place}")
        return address

    def resave(self, kind, data):
        """Load a text object and return the file that the controller would write for it."""
        return Object.from_file(self, kind, data).save()

    def reload(self, record, *, writes=()):
        """Load a record, write properties, store it as the controller does and return the new bytes."""
        obj = Object.from_record(self, record.oid >> 22, record.raw)
        for prop, datatype, value in writes:
            error, _ = obj.write(prop, datatype, value, priority=16)
            require(error in (0, UNCHANGED), f"write of {prop} refused: {ERRORS.get(error, error)}")
        return obj.store()

    def check(self, obj):
        """The controller code must accept an object and save it again with the same content."""
        if isinstance(obj, Record):
            changed = obj.differences(self.reload(obj))
        else:
            before, after = (data.decode("latin-1").splitlines()
                             for data in (obj.encode(), self.resave(obj.oid >> 22, obj.encode())))
            changed = [line for line in unified_diff(before, after, n=0, lineterm="") if line[:2] not in ("--", "++", "@@")]
        require(not changed, f"the controller would save {obj.name.decode('utf-8', 'replace')} differently: {changed[:8]}")

    def check_device(self, device):
        """Check all objects of an application. Returns the number of equal ones and the exceptions."""
        equal, other = 0, {}
        for oid, obj in sorted(device.objects.items()):
            if oid >> 22 == 8:  # the object of the controller itself belongs to its main program
                continue
            try:
                self.check(obj)
                equal += 1
            except ValueError as error:
                other[oid] = str(error)
        return equal, other

    def value(self, datatype=0, value=None):
        """A value structure with one scalar, a text or nothing."""
        m = self.machine
        address = m.call(self.support["HELPER_CreateValueStruct"])
        m.write(address, bytes(16))
        if datatype:
            data = struct.pack("<II", m.text(value), len(value)) if datatype == 10 else \
                struct.pack("<" + SCALARS[datatype], value).ljust(4, b"\0")
            m.write(address, struct.pack("<IhBx", datatype, 0, 1))
            m.write(address + 8, data)
        return address

    def decode(self, address):
        """The data type, element count and value of a value structure."""
        m = self.machine
        kind, count, pointer, size = struct.unpack("<IhxxII", m.read(address, 16))
        if count < 0:  # an empty list
            return kind, []
        if kind == 10:
            if not count:
                return kind, m.read(pointer, size) if pointer else b""
            items = struct.iter_unpack("<IHxx", m.read(pointer, 8 * count))
            return kind, [m.read(start, size) for start, size in items]
        if kind == 23:  # the priority table: a storage tag and eight bytes of value for each entry
            return kind, [m.read(pointer + 12 * i, 12) for i in range(count)]
        if count or kind not in SCALARS:
            return kind, (count, m.read(address + 8, 8))
        return kind, struct.unpack("<" + SCALARS[kind], m.read(address + 8, struct.calcsize(SCALARS[kind])))[0]


class Object:
    """One object in the memory of the machine."""

    def __init__(self, code, kind, address):
        require(address, "the controller code did not create the object")
        self.code, self.kind, self.address = code, kind, address

    @classmethod
    def create(cls, code, oid, name):
        m, kind = code.machine, oid >> 22
        return cls(code, kind, m.call(code.function(kind, CREATE), m.text(name), oid))

    @classmethod
    def from_record(cls, code, kind, record):
        """Let the controller code read one record of a binary table."""
        m, out = code.machine, code.machine.allocate(8)
        require(kind in RECORDS and len(record) == LAYOUT[RECORDS[kind]][0], "wrong record size")
        code.files.content[RECORDS[kind]] = bytearray(record)
        m.write(out, bytes(4))
        with code.files.handle(m, RECORDS[kind]) as handle:
            error = m.call(code.function(kind, FROM_RECORD), 1, handle, out) & 255
        code.guard()
        require(not error, f"the controller code refused the record: {ERRORS.get(error, error)}")
        return cls(code, kind, m.word(out))

    @classmethod
    def from_file(cls, code, kind, data):
        """Let the controller code read a text object."""
        m, out = code.machine, code.machine.allocate(8)
        code.files.content["object"] = bytearray(data)
        m.write(out, bytes(4))
        error = m.call(code.function(kind, FROM_FILE), m.text(b"object"), out) & 255
        code.guard()
        require(not error, f"the controller code refused the object: {ERRORS.get(error, error)}")
        return cls(code, kind, m.word(out))

    def save(self):
        """Let the controller code write the object as a text file and return its content."""
        m, code = self.code.machine, self.code
        error = m.call(code.function(self.kind, TO_FILE), self.address, m.text(b"object")) & 255
        code.guard()
        require(not error, f"the controller code did not save the object: {ERRORS.get(error, error)}")
        return bytes(code.files.content["object"])

    def store(self):
        """Let the controller code save the object to its place in the table and return the saved record."""
        m, code = self.code.machine, self.code
        m.memory[m.stack - 0x4000 - BASE:m.stack - BASE] = bytes([OLD]) * 0x4000  # the record is built on the stack
        with code.files.handle(m, RECORDS[self.kind]) as handle:
            error = m.call(code.function(self.kind, STORE), self.address, handle) & 255
        code.guard()
        require(not error, f"the controller code did not store the record: {ERRORS.get(error, error)}")
        return bytes(code.files.content[RECORDS[self.kind]])

    def read(self, prop, index=-1, access=0):
        """The data type and value of a property, or the error text of the controller code."""
        m = self.code.machine
        cursor, value = m.allocate(16), self.code.value()
        m.write(cursor, struct.pack("<4I", prop, 0, 0, 0))
        error = m.call(self.code.function(self.kind, READ), self.address, access, prop, index, 0,
                       cursor, value) & 255  # the fifth argument is passed on but never used
        return ERRORS.get(error, error) if error else self.code.decode(value)

    def write(self, prop, datatype, value, *, index=-1, priority=0, access=0):
        """Write a property and return the error code and the list of properties that changed."""
        m = self.code.machine
        changes = m.allocate(8)
        m.write(changes, bytes(4))
        error = m.call(self.code.function(self.kind, WRITE), self.address, access, prop, index, priority,
                       self.code.value(datatype, value), changes) & 255
        item, changed = m.word(changes), []
        while item:
            number, place, data, _, following = struct.unpack("<5I", m.read(item, 20))
            changed.append((number, signed(place), self.code.decode(data)))
            item = following
        return error, changed


def main():
    parser = argparse.ArgumentParser(description="Send every object of a local Device folder through the controller's "
                                                 "own object code and report what it would save differently.")
    parser.add_argument("firmware", type=Path, help="local copy with lib/default and objecttypes")
    parser.add_argument("device", type=Path)
    args = parser.parse_args()
    try:
        # The code reads some texts from odd addresses. The result has been the same with "turn".
        equal, other = ObjectCode(args.firmware, odd="correct").check_device(Device(read_files(args.device)[0]))
        print(json.dumps(dict(equal=equal, different=other), indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
