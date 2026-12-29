"""Run a compiled Ouflex application on this computer with the user's own function block libraries.

The blocks are the local ARM files of the application itself, executed by ouflex_arm. This module does
the part of the controller around them: it moves values between the points and the pins, keeps the time
and runs each program group at its own interval. It reads local files only and never contacts a device.
"""

import argparse
import json
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta

from ouflex_arm import BASE, Machine, clock_bytes
from ouflex_model import Device, Record, digest, read_files, require

INPUT, OUTPUT, WRITABLE, STATE = 0, 1, 2, 4  # pin types in applications.xml
REAL, BINARY, BITS = 8, 29, 12
MULTIPLEXER = 138
TYPES = {1: "boolean", 2: "unsigned8", 3: "unsigned16", 4: "unsigned32", 5: "signed", REAL: "real", BITS: "bits",
         BINARY: "binary"}
# Bits of the status byte that SensorWatchAn reads from its input pin. Blocks with optional inputs leave
# out every input whose status byte is 15, so this value marks a pin without a source.
MANUAL, BUS_FAULT, SENSOR_FAULT, UNCONNECTED = 2, 4, 8, 15
PIN, VALUE, STATUS = 40, 28, 38  # size of one pin in memory, and the places of its value and status
DIRECTIONS = ("input", "output", None, "internal")
PREFIX = "libOumanComponents."


@dataclass(frozen=True)
class Pin:
    name: str
    direction: str
    kind: int
    default: float


class BlockType:
    """One function block library: its pins with their types and default values.

    The internal variables follow the pins in the same table. A library counts only its pins, so the
    size of the table tells how many variables there are.
    """

    def __init__(self, machine, name, data, table):
        self.machine, self.name, self.sha256 = machine, name, digest(data)
        self.library, self.table = machine.load(data, name), table
        block = Block(self, "Catalog")
        self.pins, self.count = tuple(block.describe()), block.count
        require([p.direction == "internal" for p in self.pins] == sorted(p.direction == "internal" for p in self.pins)
                and sum(p.direction != "internal" for p in self.pins) == self.count, f"unknown pin order in {name}")
        self.index = {pin.name: i for i, pin in enumerate(self.pins)}
        require(len(self.index) == len(self.pins), f"{name} has two pins with one name")


class Block:
    """One instance in the memory of the machine. Several instances share the code of their type."""

    def __init__(self, kind, label):
        self.kind, machine = kind, kind.machine
        name = machine.text(label.encode("ascii"))
        self.address = machine.call(kind.library["create"], name, 1, kind.table)
        machine.release(name)
        require(self.address, f"{kind.name} could not be created")
        self.count, self.pins = machine.read(self.address + 20, 1)[0], machine.word(self.address + 24)
        self.size, rest = divmod(machine.sizes[self.pins], PIN)
        require(not rest and self.count <= self.size, f"unknown pin table in {kind.name}")
        self.execute = kind.library["execute"]

    def describe(self):
        machine = self.kind.machine
        for i in range(self.size):
            raw = machine.read(self.pins + PIN * i, PIN)
            kind, = struct.unpack_from("<I", raw, 20)
            require(raw[0] in (0, 1, 3) and kind in TYPES, f"unknown pin in {self.kind.name}")
            value, = struct.unpack_from("<f" if kind == REAL else "<I", raw, VALUE)
            name = machine.string(struct.unpack_from("<I", raw, 4)[0]).decode("ascii")
            yield Pin(name, DIRECTIONS[raw[0]], kind, value)

    def place(self, index):
        """The pin's value as an index into the memory view of its type, and the place of its status byte."""
        start = self.pins + PIN * index - BASE
        return start + VALUE >> 2, start + STATUS

    def set(self, name, value, status=0):
        index = self.kind.index[name]
        word, state = self.place(index)
        view = self.kind.machine.floats if self.kind.pins[index].kind == REAL else self.kind.machine.words
        view[word] = value
        self.kind.machine.memory[state] = status

    def get(self, name):
        index = self.kind.index[name]
        view = self.kind.machine.floats if self.kind.pins[index].kind == REAL else self.kind.machine.words
        return view[self.place(index)[0]]

    def step(self):
        result = self.kind.machine.call(self.execute, self.address)
        require(result == 0, f"{self.kind.name} returned {result}")


class Blocks:
    """The function block libraries of a local Device folder, with one clock for all of them."""

    def __init__(self, files, start=datetime(2026, 1, 15, 12, 0)):
        self.data = {path.rsplit("/", 1)[-1].removeprefix(PREFIX).removesuffix(".so"): data
                     for path, data in files.items() if path.startswith("primitivetypes/")}
        self.start, self.elapsed, self.types, self.messages = start, 0, {}, []
        self.machine = Machine({"OSDEP_GetTickCount": lambda *_: self.elapsed + 60_000,
                                "OSDEP_GetLocalTime": self.local_time,
                                "OSDEP_MEM_Malloc": lambda machine, size, *_: machine.allocate(size)}, 1 << 25)
        self.table = self.machine.allocate(64)
        debug = self.machine.host("debug", lambda *_: 0)  # the only controller function that the blocks call
        self.machine.write(self.table, struct.pack("<I", debug))

    @property
    def now(self):
        return self.start + timedelta(milliseconds=self.elapsed)

    def local_time(self, machine, target, *_):
        machine.write(target, clock_bytes(self.now))

    def type(self, name):
        if name not in self.types:
            require(name in self.data, f"missing function block library {name}")
            self.types[name] = BlockType(self.machine, name, self.data[name], self.table)
        return self.types[name]

    def new(self, name, label="Block"):
        return Block(self.type(name), label)

    def catalog(self):
        """Interfaces as the libraries themselves declare them."""
        return {name: dict(sha256=self.type(name).sha256,
                           pins=[dict(name=p.name, direction=p.direction, type=TYPES[p.kind], default=p.default)
                                 for p in self.type(name).pins])
                for name in sorted(self.data)}


class Simulation:
    """An application whose groups run on simulated time. Points are addressed by object and property."""

    def __init__(self, files, start=datetime(2026, 1, 15, 12, 0)):
        self.device = Device(files)
        self.blocks = Blocks(files, start)
        self.values, self.status, self.groups, self.members = {}, {}, [], {}
        for oid, obj in self.device.objects.items():
            if isinstance(obj, Record):
                self.values[oid, 85] = obj.stored_scalar if obj.stored_scalar is not None else 0
            elif oid >> 22 in (0, 1, 3, 4, 17, 138):
                rows = obj.one(85).rows  # a schedule that has not run yet has no present value
                value = float(rows[0][1][0]) if rows else 0
                self.values[oid, 85] = value if oid >> 22 < 2 else int(value)
            if oid >> 22 == MULTIPLEXER:  # passes its value on to the points in its reference list
                self.members[oid, 85] = [(int(row[1]), int(row[2])) for _, row in obj.one(54).rows]
        for app in self.device.root.findall("application"):
            steps = [self.link(block) for block in app]
            self.groups.append((app.get("name"), int(app.get("execution_interval")), steps))
        self.tick = min(interval for _, interval, _ in self.groups)
        require(all(interval % self.tick == 0 for _, interval, _ in self.groups), "intervals need a common step")

    def link(self, element):
        """Create one block and the lists of its value transfers."""
        block = self.blocks.new(element.get("filename").removeprefix(PREFIX), element.get("name"))
        pins, machine, reads, writes = block.kind.pins, self.blocks.machine, [], []
        # An application lists the internal variables of a block only if it stores them in points.
        require(len(element) in (block.count, len(pins)) and
                [p.name for p in pins[:len(element)]] == [p.get("name") for p in element],
                f"{element.get('name')} has other pins")
        for i, (pin, xml) in enumerate(zip(pins, element)):
            oid, prop, kind = (int(xml.get(k)) for k in ("object_id", "property_id", "type"))
            require(kind in (INPUT, OUTPUT, WRITABLE, STATE), f"unknown pin type in {element.get('name')}")
            require(kind in dict(input=(INPUT, WRITABLE), output=(OUTPUT,), internal=(STATE,))[pin.direction],
                    f"{element.get('name')}.{pin.name} has another direction")
            word, state = block.place(i)
            if not oid:
                machine.memory[state] = UNCONNECTED if pin.direction == "input" else 0
                continue
            view = machine.floats if pin.kind == REAL else machine.words
            convert = float if pin.kind == REAL else int
            if kind != OUTPUT:
                self.values.setdefault((oid, prop), convert(pin.default) if prop != 85 else 0)
                reads.append((view, word, convert, (oid, prop), state))
            if kind != INPUT:
                writes += ((view, word, key) for key in [(oid, prop), *self.members.get((oid, prop), ())])
        return block, reads, writes

    def scan(self, steps):
        values, status, memory = self.values, self.status, self.blocks.machine.memory
        for block, reads, writes in steps:
            for view, word, convert, key, state in reads:
                view[word] = convert(values[key])
                memory[state] = status.get(key[0], 0)
            block.step()
            for view, word, key in writes:
                values[key] = view[word]

    def run(self, seconds):
        """Let the application run. A group's first turn comes one interval after the start."""
        end = self.blocks.elapsed + round(seconds * 1000)
        while self.blocks.elapsed + self.tick <= end:
            self.blocks.elapsed += self.tick
            for _, interval, steps in self.groups:
                if self.blocks.elapsed % interval == 0:
                    self.scan(steps)

    def read(self, oid, prop=85):
        return self.values[oid, prop]

    def write(self, oid, value, *, prop=85, status=0):
        """Set a point from outside, for example a sensor. The status is that of the input itself."""
        require((oid, prop) in self.values, f"unknown point {oid}/{prop}")
        for key in [(oid, prop), *self.members.get((oid, prop), ())]:
            self.values[key] = value
        self.status[oid] = status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("catalog", help="list the pins of every local function block library").add_argument("device")
    trial = commands.add_parser("run", help="run a compiled application offline and print chosen points")
    trial.add_argument("device")
    trial.add_argument("--seconds", type=float, default=60)
    trial.add_argument("--every", type=float, default=10)
    trial.add_argument("--set", action="append", default=[], metavar="ID=VALUE", help="value of an input point")
    trial.add_argument("--show", action="append", default=[], type=int, metavar="ID")
    args = parser.parse_args()
    try:
        files = read_files(args.device)[0]
        if args.action == "catalog":
            print(json.dumps(Blocks(files).catalog(), indent=2))
            return
        require(0 < args.every <= args.seconds, "the step must be shorter than the run")
        simulation = Simulation(files)
        for item in args.set:
            oid, value = item.split("=")
            simulation.write(int(oid), float(value))
        while simulation.blocks.elapsed < args.seconds * 1000:
            simulation.run(args.every)
            print(json.dumps(dict(second=simulation.blocks.elapsed / 1000,
                                  **{str(oid): simulation.read(oid) for oid in args.show})))
    except (OSError, ValueError, LookupError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
