"""Run a compiled Ouflex application on this computer.

The function blocks are either our own models or the ARM library files of the user's own application, executed
by ouflex_arm. This module does the part of the controller around them: it moves values between the points and
the pins, keeps the time, runs each program group at its own interval and plays the part of the alarm and
schedule objects. It never contacts a device.
"""

import argparse
import json
import struct
from dataclasses import dataclass
from datetime import datetime

from ouflex_arm import BASE, Machine, clock_bytes, single
from ouflex_blocks import CATALOG, PORTS, PREFIX, UNCONNECTED, Clock, Model
from ouflex_model import Device, Record, digest, read_files, require

INPUT, OUTPUT, WRITABLE, STATE = 0, 1, 2, 4  # pin types in applications.xml
REAL, BINARY, BITS = 8, 29, 12
MULTIPLEXER = 138
TYPES = {1: "boolean", 2: "unsigned8", 3: "unsigned16", 4: "unsigned32", 5: "signed", REAL: "real", BITS: "bits",
         BINARY: "binary"}
PIN, VALUE, STATUS = 40, 28, 38  # size of one pin in memory, and the places of its value and status
DIRECTIONS = ("input", "output", None, "internal")
START = datetime(2026, 1, 15, 12, 0)
SCHEDULE, ALARM = 17, 9
EVENT, ACKED, ENTRY, LEAVE, COMMAND = 36, 0, 619, 620, 632  # properties of an alarm: state, acknowledged, delays, command


@dataclass(frozen=True)
class Pin:
    name: str
    direction: str
    kind: int
    default: float

    @property
    def type(self):
        return TYPES[self.kind]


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

    def differences(self):
        """Where the library differs from the block catalogue."""
        if self.name not in CATALOG:
            return ["not in the catalogue"]
        found = [] if self.sha256 == CATALOG[self.name]["sha256"] else ["another version of the library"]
        listed = [p for p in PORTS[self.name].values() if p.direction != "internal"]
        if [(p.name, p.direction, p.type) for p in self.pins[:self.count]] != [(p.name, p.direction, p.type) for p in listed]:
            found.append("other pins")
        elif any(abs(p.default - q.default) > 1e-6 for p, q in zip(self.pins, listed)):
            found.append("other default values")
        return found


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

    def place(self, name):
        """Where the value and the status of a pin are, as a memory view and an index for each."""
        index, machine = self.kind.index[name], self.kind.machine
        start = self.pins + PIN * index - BASE
        view = machine.floats if self.kind.pins[index].kind == REAL else machine.words
        return view, start + VALUE >> 2, machine.memory, start + STATUS

    def set(self, name, value, status=0):
        view, word, memory, state = self.place(name)
        view[word], memory[state] = value, status

    def get(self, name):
        view, word, _, _ = self.place(name)
        return view[word]

    def step(self):
        result = self.kind.machine.call(self.execute, self.address)
        require(result == 0, f"{self.kind.name} returned {result}")


class Blocks:
    """The function block libraries of a local Device folder, with one clock for all of them."""

    def __init__(self, files, clock=None):
        self.data = {path.rsplit("/", 1)[-1].removeprefix(PREFIX).removesuffix(".so"): data
                     for path, data in files.items() if path.startswith("primitivetypes/")}
        self.clock, self.types = clock or Clock(START), {}
        self.machine = Machine({"OSDEP_GetTickCount": lambda *_: self.clock.ticks,
                                "OSDEP_GetLocalTime": self.local_time,
                                "OSDEP_MEM_Malloc": lambda machine, size, *_: machine.allocate(size)}, 1 << 25)
        self.table = self.machine.allocate(64)
        debug = self.machine.host("debug", lambda *_: 0)  # the only controller function that the blocks call
        self.machine.write(self.table, struct.pack("<I", debug))

    def local_time(self, machine, target, *_):
        machine.write(target, clock_bytes(self.clock.now))

    def type(self, name):
        if name not in self.types:
            require(name in self.data, f"missing function block library {name}")
            self.types[name] = BlockType(self.machine, name, self.data[name], self.table)
        return self.types[name]

    def new(self, name, label="Block"):
        return Block(self.type(name), label)

    def pins(self, name):
        return self.type(name).pins

    def differences(self):
        """Every local library that does not agree with the block catalogue."""
        return {name: found for name in sorted(self.data) if (found := self.type(name).differences())}


class Models:
    """The same blocks as our own models. They need no library files."""

    def __init__(self, clock=None):
        self.clock = clock or Clock(START)

    def new(self, name, label="Block"):
        return Model(name, self.clock)

    def pins(self, name):
        require(name in PORTS, f"unknown function block {name}")
        return tuple(PORTS[name].values())


class Alarm:
    """An alarm object: it waits for the delays and keeps the event state and the acknowledged transitions.

    The alarm engine of the controller goes through all alarms every 450 ms, for the first time 10.8 s after its
    start. A decision takes effect on the turn after it, and a change of the condition in between goes unnoticed.
    """
    TURN, FIRST = 450, 10_800  # milliseconds
    TO_ALARM, TO_NORMAL = 0x80, 0x20  # bits of the acknowledged transitions

    def __init__(self, state=0, acked=0xFF, entry=0, leave=0):
        self.state, self.acked, self.entry, self.leave = state, acked, entry, leave
        self.active, self.changed, self.since, self.decided, self.command = False, True, None, False, False

    def notice(self, active):
        """Tell the present condition."""
        if active != self.active:
            self.active, self.changed = active, True

    def turn(self, now):
        """One turn at a time in milliseconds. True when an acknowledgement ended the turn of the whole engine."""
        if self.command:
            self.command = False
            self.acked |= self.TO_ALARM if self.state else self.TO_NORMAL
            return True
        if self.decided:
            self.state = 0 if self.state else 2
            self.acked &= ~(self.TO_ALARM if self.state else self.TO_NORMAL)
            self.decided = self.changed = False
        elif self.since is not None:
            if self.active == bool(self.state):
                self.since = None
            elif (now - self.since) // 1000 >= (self.leave if self.state else self.entry):
                self.since, self.decided = None, True
        elif self.changed and self.active != bool(self.state):
            if self.leave if self.state else self.entry:
                self.since = now
            else:
                self.decided = True
        return False


class Schedule:
    """The weekly program of a schedule object. The last change of the past seven days, today included, is in force."""

    def __init__(self, obj):
        fields = obj.fields()
        require(not fields["exceptions"], "exceptions of a schedule cannot be simulated")
        self.week = [[(tuple(map(int, day[i:i + 3])), self.number(*day[i + 4:i + 6])) for i in range(1, len(day), 6)]
                     for day in fields["week"]]
        self.default = self.number(*fields["schedule_default"]) if fields["schedule_default"] else 0
        self.manual = fields["out_of_service"] == b"1"

    @staticmethod
    def number(letter, value):
        return single(float(value)) if letter in ("G", b"G") else int(value)

    def value(self, now):
        for back in range(7):
            past = [value for time, value in self.week[(now.weekday() - back) % 7]
                    if back or time <= (now.hour, now.minute, now.second)]
            if past:
                return past[-1]
        return self.default


class Simulation:
    """An application whose groups run on simulated time. Points are addressed by object and property."""

    def __init__(self, files, start=START, *, models=False):
        """Uses the library files of the application, or our own models when `models` is true."""
        self.device = Device(files, libraries=not models)
        self.clock = Clock(start)
        self.blocks = Models(self.clock) if models else Blocks(files, self.clock)
        self.values, self.status, self.groups, self.members = {}, {}, [], {}
        self.alarms, self.schedules, self.turn, self.minute = [], {}, Alarm.FIRST, None
        for oid, obj in self.device.objects.items():
            if isinstance(obj, Record):
                value = obj.stored_scalar if obj.stored_scalar is not None else 0
                self.values[oid, 85] = single(value) if obj.datatype == REAL else value
            elif oid >> 22 in (0, 1, 3, 4, 17, 138):
                rows = obj.one(85).rows  # a schedule that has not run yet has no present value
                value = float(rows[0][1][0]) if rows else 0
                self.values[oid, 85] = single(value) if oid >> 22 < 2 else int(value)
            if oid >> 22 == MULTIPLEXER:  # passes its value on to the points in its reference list
                self.members[oid, 85] = [(int(row[1]), int(row[2])) for _, row in obj.one(54).rows]
            elif oid >> 22 == SCHEDULE:
                self.schedules[oid] = Schedule(obj)
            elif oid >> 22 == ALARM:
                self.watch(oid, obj)
        for app in self.device.root.findall("application"):
            steps = [self.link(block) for block in app]
            self.groups.append((app.get("name"), int(app.get("execution_interval")), steps))
        self.tick = min(interval for _, interval, _ in self.groups)
        require(all(interval % self.tick == 0 for _, interval, _ in self.groups), "intervals need a common step")
        self.alarms = [item for item in self.alarms if item[2] in self.values]  # others watch parts that are not simulated
        self.services()

    def link(self, element):
        """Create one block and the lists of its value transfers."""
        kind = element.get("filename").removeprefix(PREFIX)
        block, pins, reads, writes = self.blocks.new(kind, element.get("name")), self.blocks.pins(kind), [], []
        # An application lists the internal variables of a block only if it stores them in points.
        require(len(element) in (sum(p.direction != "internal" for p in pins), len(pins)) and
                [p.name for p in pins[:len(element)]] == [p.get("name") for p in element],
                f"{element.get('name')} has other pins")
        for pin, xml in zip(pins, element):
            oid, prop, way = (int(xml.get(k)) for k in ("object_id", "property_id", "type"))
            require(way in (INPUT, OUTPUT, WRITABLE, STATE), f"unknown pin type in {element.get('name')}")
            require(way in dict(input=(INPUT, WRITABLE), output=(OUTPUT,), internal=(STATE,))[pin.direction],
                    f"{element.get('name')}.{pin.name} has another direction")
            view, key, states, state = block.place(pin.name)
            if not oid:
                if pin.direction != "internal":
                    states[state] = UNCONNECTED if pin.direction == "input" else 0
                continue
            convert = float if pin.type == "real" else int
            if way != OUTPUT:
                self.values.setdefault((oid, prop), convert(pin.default) if prop != 85 else 0)
                reads.append((view, key, convert, (oid, prop), states, state))
            if way != INPUT:
                writes += ((view, key, point) for point in [(oid, prop), *self.members.get((oid, prop), ())])
        return block, reads, writes

    def watch(self, oid, obj):
        """An alarm object that is in use, with the point that it watches and the value that means an alarm."""
        fields = obj.fields()
        _, entry, leave, _, _, wanted = map(int, fields["condition"])
        _, source, prop, _ = map(int, fields["source"])
        state, acked = (int(obj.scalar(n)) for n in (EVENT, ACKED))
        self.values.update({(oid, EVENT): state, (oid, ACKED): acked, (oid, ENTRY): entry, (oid, LEAVE): leave, (oid, COMMAND): 0})
        if fields["in_use"] == b"1":
            self.alarms.append((oid, Alarm(state, acked, entry, leave), (source, prop), wanted))

    def services(self):
        """Let the schedules and the alarm engine do what is due at the present time."""
        values, now = self.values, self.clock.now
        if self.minute != (minute := now.replace(second=0, microsecond=0)):  # how often the controller does it is unknown
            self.minute = minute
            values.update({(oid, 85): item.value(now) for oid, item in self.schedules.items() if not item.manual})
        while self.turn <= self.clock.elapsed:
            for oid, alarm, _, _ in self.alarms:
                alarm.entry, alarm.leave, alarm.command = (values[oid, prop] for prop in (ENTRY, LEAVE, COMMAND))
                before, ended = alarm.state, alarm.turn(self.turn)
                values[oid, EVENT], values[oid, ACKED] = alarm.state, alarm.acked
                if ended or alarm.state != before:
                    values[oid, COMMAND] = 0
                if ended:
                    break
            self.turn += Alarm.TURN

    def scan(self, steps):
        values, status = self.values, self.status
        for block, reads, writes in steps:
            for view, key, convert, point, states, state in reads:
                view[key] = convert(values[point])
                states[state] = status.get(point[0], 0)
            block.step()
            for view, key, point in writes:
                values[point] = view[key]
        for _, alarm, source, wanted in self.alarms:
            alarm.notice(values[source] == wanted)

    def run(self, seconds):
        """Let the application run. A group's first turn comes one interval after the start."""
        end = self.clock.elapsed + round(seconds * 1000)
        while self.clock.elapsed + self.tick <= end:
            self.clock.elapsed += self.tick
            self.services()
            for _, interval, steps in self.groups:
                if self.clock.elapsed % interval == 0:
                    self.scan(steps)

    def read(self, oid, prop=85):
        return self.values[oid, prop]

    def write(self, oid, value, *, prop=85, status=0):
        """Set a point from outside, for example a sensor. The status is that of the input itself."""
        require((oid, prop) in self.values, f"unknown point {oid}/{prop}")
        for key in [(oid, prop), *self.members.get((oid, prop), ())]:
            self.values[key] = value if isinstance(value, int) else single(value)
        self.status[oid] = status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="compare the local block libraries with the catalogue").add_argument("device")
    trial = commands.add_parser("run", help="run a compiled application offline and print chosen points")
    trial.add_argument("device")
    trial.add_argument("--models", action="store_true", help="use our own models instead of the library files")
    trial.add_argument("--seconds", type=float, default=60)
    trial.add_argument("--every", type=float, default=10)
    trial.add_argument("--set", action="append", default=[], metavar="ID=VALUE", help="value of an input point")
    trial.add_argument("--show", action="append", default=[], type=int, metavar="ID")
    args = parser.parse_args()
    try:
        files = read_files(args.device)[0]
        if args.action == "check":
            blocks = Blocks(files)
            print(json.dumps(dict(libraries=len(blocks.data), differences=blocks.differences()), indent=2))
            return
        require(0 < args.every <= args.seconds, "the step must be shorter than the run")
        simulation = Simulation(files, models=args.models)
        for item in args.set:
            oid, value = item.split("=")
            simulation.write(int(oid), float(value))
        while simulation.clock.elapsed < args.seconds * 1000:
            simulation.run(args.every)
            print(json.dumps(dict(second=simulation.clock.elapsed / 1000,
                                  **{str(oid): simulation.read(oid) for oid in args.show})))
    except (OSError, ValueError, LookupError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
