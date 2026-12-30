"""A whole application from one design file: points, blocks, alarms, time programs, menus and Modbus map.

A design uses names instead of object IDs. This module checks it, works out the execution order and writes the
files on top of ouflex_base. Sensors and outputs are internal points with a planned channel. A design that
switches a physical channel on is refused. The module never contacts a device.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from difflib import get_close_matches
from heapq import heapify, heappop, heappush
from pathlib import Path

import ouflex_base as base
import ouflex_model as model
from ouflex_blocks import ALARM_PINS, APPROXIMATE, CATALOG, PORTS
from ouflex_compiler import SOFT_START, neutral_outputs, unique_keys
from ouflex_model import Record, read_files, reference, require
from ouflex_runtime import EVENT, START, Simulation

NUMBER = int, float
POINT = dict(note=str, register=int)
SHOWN = dict(unit=str, step=NUMBER, states=dict)
CHANNEL = dict(channel=str, signal=str, enabled=bool)
# The keys of each part of a design and the types of their values. A star marks a key that must be there.
KEYS = {
    "design": {"schema*": int, "name*": str, "title": str, "note": str, "sensors": dict, "settings": dict, "values": dict,
               "outputs": dict, "schedules": dict, "alarms": dict, "groups*": list, "pages": list},
    "sensors": {"text*": str, "value*": (*NUMBER, bool), "limits": list} | POINT | SHOWN | CHANNEL,
    "settings": {"text*": str, "value*": (*NUMBER, bool), "limits": list, "preliminary": bool, "level": int} | POINT | SHOWN,
    "values": {"text*": str, "from*": str} | POINT | SHOWN,
    "outputs": {"text*": str, "from*": str} | POINT | SHOWN | CHANNEL,
    "schedules": {"text*": str, "week*": list, "default": (int, bool), "states": dict, "preliminary": bool} | POINT,
    "alarms": {"text*": str, "from*": str, "entry": int, "exit": int, "priority": int, "group": int, "category": int,
               "shows": str} | POINT,
    "alarm": {"text*": str, "category": int, "shows": str} | POINT,
    "group": {"name*": str, "interval*": int, "blocks*": list, "note": str},
    "block": {"name*": str, "type*": str, "inputs": dict, "alarm": dict, "x": NUMBER, "y": NUMBER, "note": str},
    "page": {"name*": str, "title*": str, "rows*": list},
    "row": {"point": str, "page": str, "curve": str, "text": str, "hide": list, "level": int},
}
KEYS = {kind: {key.rstrip("*"): (types, key.endswith("*")) for key, types in keys.items()} for kind, keys in KEYS.items()}
SECTIONS = "sensors", "settings", "values", "outputs", "schedules", "alarms"
FIRST_REGISTER = dict(sensors=1000, settings=2000, values=3000, outputs=4000, alarms=5000, schedules=14000)
REGISTERS = dict(alarms=1, schedules=362)  # other points have two registers each
FIRST_PAGE = 100
FIRST_ID = {kind: kind << 22 | 0xD0000 for kind in (2, 5)} | {9: base.CARD_ALARM + 1, 17: base.ROUTING + 10}
ON_OFF = "O"  # type letter of the values in a schedule that controls blocks
DAYS = "mon", "tue", "wed", "thu", "fri", "sat", "sun"
INTERVALS = 100, 200, 500, 1000, 2000, 5000, 10000
# Inputs that must stay above zero: a drive time or a period of zero makes the block jump or stop.
POSITIVE = {(kind, pin) for kind in ("MotorDriverV", "MotorDriver3p") for pin in ("OpenTime", "CloseTime")} | \
    {("Pid", "P"), ("HW_Pid", "P"), ("Pwm", "Interval"), ("Pid", "CtrlSpace"), ("HW_Pid", "CtrlSpace")}
CURVE = "Out1 In2 Out2 In3 Out3 In4 Out4 Out5 Min Max".split()  # rows of the heating curve page in their order
CURVE_TEXTS = dict(Out1="Supply at −20 °C|Menovesi, ulkona −20 °C", In2="Outdoor point 2|Ulkolämpötila 2",
                   Out2="Supply at point 2|Menovesi 2", In3="Outdoor point 3|Ulkolämpötila 3", Out3="Supply at point 3|Menovesi 3",
                   In4="Outdoor point 4|Ulkolämpötila 4", Out4="Supply at point 4|Menovesi 4",
                   Out5="Supply at +20 °C|Menovesi, ulkona +20 °C", Min="Lowest supply|Minimiraja", Max="Highest supply|Maksimiraja")
ALARM_SETTINGS = dict(
    Enable="In use|Käytössä", EntryDelay="Delay before alarm|Tuloviive", ExitDelay="Delay before return|Poistumisviive",
    Priority="Priority|Prioriteetti", Group="Group|Ryhmä", LowLimit="Low limit|Alaraja", HighLimit="High limit|Yläraja",
    MaxDeviation="Largest deviation|Suurin poikkeama", Hysteresis="Hysteresis|Hystereesi")
ALARM_GROUPS = {1: "Building automation|Kiinteistöautomaatio", 2: "Burglar alarm|Murtovalvonta", 3: "Fire alarm|Palovalvonta"} | \
    {i: f"Routing group {i}|Reititysryhmä {i}" for i in range(4, 11)}


class DesignError(ValueError):
    """All problems of a design as (place, message), so that an editor can show each one where it belongs."""

    def __init__(self, problems):
        self.problems = problems
        more = f" (and {len(problems) - 3} more)" if len(problems) > 3 else ""
        super().__init__("; ".join(f"{where}: {message}" for where, message in problems[:3]) + more)


@dataclass
class Source:
    """What an input is connected to: a constant, a point or an output pin."""
    value: object = None
    name: str = ""  # a point, or a block when there is a pin
    pin: str = ""
    previous: bool = False  # the value of the previous round is wanted

    def __str__(self):
        return repr(self.value) if not self.name else "~" * self.previous + self.name + ("." + self.pin if self.pin else "")


@dataclass
class Block:
    name: str
    group: str
    kind: str
    data: dict
    inputs: dict = field(default_factory=dict)  # pin: Source


def near(word, choices):
    match = get_close_matches(str(word), list(choices), 1)
    return f". Did you mean {match[0]}?" if match else ""


def is_real(value):
    return not isinstance(value, bool)


class Design:
    """A checked design. Raises DesignError with every problem that was found.

    An editor also has to show an unfinished design. It turns `strict` off and gets the parts that are in order.
    """

    def __init__(self, data, *, strict=True):
        self.problems, self.data, self.pages = [], data, []
        self.points, self.section, self.blocks, self.groups = {}, {}, {}, {}
        self.targets, self.real, self.links = {}, {}, []  # output pin: point; point: whether it holds a number
        self.order, self.alarms, self.defaults, self.approximate = {}, {}, [], []
        if self.shape("design", "design", data):
            self.name, self.title = data["name"], data.get("title", data["name"])
            self.pages = data.get("pages", [])
            self.identifier("design", self.name)
            if data["schema"] != 3:
                self.problem("design", "expected schema 3")
            for step in (self.read_points, self.read_blocks, self.read_targets, self.read_inputs, self.read_order,
                         self.read_alarms, self.read_pages):
                step()
        if self.problems and strict:
            raise DesignError(self.problems)

    # Small checks

    def problem(self, where, message):
        self.problems.append((where, message))

    def shape(self, where, kind, data):
        """Whether a part of the design has the right keys with the right types."""
        before, keys = len(self.problems), KEYS[kind]
        if not isinstance(data, dict):
            self.problem(where, "expected an object with names and values")
            return False
        for key in data.keys() - keys.keys():
            self.problem(where, f"unknown key {key}{near(key, keys)}")
        for key, (types, needed) in keys.items():
            value = data.get(key)
            if key not in data:
                if needed:
                    self.problem(where, f"{key} is missing")
            elif not isinstance(value, types) or isinstance(value, bool) and bool not in (types if isinstance(types, tuple) else (types,)):
                self.problem(where, f"{key} has a value of the wrong type")
            elif key in ("text", "title"):
                self.words(where, value)
        return len(self.problems) == before

    def words(self, where, text):
        parts = text.split("|") if isinstance(text, str) else []
        if not (1 <= len(parts) <= 2 and all(part.strip() for part in parts)):
            self.problem(where, "a text needs one part, or English|Finnish")
        elif re.search(r"[;{}$#\x00-\x1f]", text) or max(len(part.encode()) for part in parts) > 120:
            self.problem(where, "a text must be short and must not contain ; { } $ # or line breaks")

    def identifier(self, where, name):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", str(name)):
            self.problem(where, "a name begins with a letter and has at most 31 letters, digits or underscores")
        elif name.lower() in ("basicobjects", "deviceobject"):
            self.problem(where, "this name is reserved")

    def claim(self, where, name):
        """A name that must be the only one of its kind in the whole design."""
        self.identifier(where, name)
        if str(name).lower() in {other.lower() for other in (*self.points, *self.blocks)}:
            self.problem(where, f"the name {name} is used twice")
            return False
        return True

    def states(self, where, data):
        for number, text in data.get("states", {}).items():
            if not re.fullmatch(r"-?\d{1,5}", number):
                self.problem(where, f"the state {number} is not a whole number")
            self.words(where, text)

    # Points

    def read_points(self):
        channels = set()
        for section in SECTIONS:
            for name, data in self.data.get(section, {}).items():
                if not self.claim(name, name) or not self.shape(name, section, data):
                    continue
                self.points[name], self.section[name] = data, section
                self.states(name, data)
                if data.get("unit", "") not in model.UNITS:
                    self.problem(name, f"unknown unit {data['unit']}. Known units: {' '.join(filter(None, model.UNITS))}")
                if data.get("step", 1) <= 0:
                    self.problem(name, "the step must be above zero")
                if section in ("sensors", "settings"):
                    self.real[name] = is_real(data["value"])
                    self.limits(name, data)
                elif section == "schedules":
                    self.real[name] = False
                    week(data["week"], lambda message, where=name: self.problem(where, message))
                if section in ("sensors", "outputs"):
                    self.channel(name, data, section, channels)

    def limits(self, name, data):
        value, limits = data["value"], data.get("limits")
        if limits is None:
            return
        if not is_real(value) or len(limits) != 2 or not all(isinstance(n, NUMBER) and is_real(n) for n in limits) or \
                limits[0] >= limits[1]:
            self.problem(name, "limits are the lowest and the highest value of a number")
        elif not limits[0] <= value <= limits[1]:
            self.problem(name, f"the value {value} is outside {limits[0]}…{limits[1]}")

    def channel(self, name, data, section, used):
        channel, known = data.get("channel"), base.INPUTS if section == "sensors" else base.OUTPUTS
        if data.get("enabled"):
            self.problem(name, "physical channels are not in use yet. Set enabled to false")
        if channel is None:
            return
        if channel not in known.values():
            self.problem(name, f"unknown channel {channel}{near(channel, known.values())}")
        elif channel in used:
            self.problem(name, f"the channel {channel} is planned twice")
        used.add(channel)

    # Blocks and wires

    def read_blocks(self):
        for index, group in enumerate(self.data["groups"]):
            where = group.get("name", f"group {index + 1}") if isinstance(group, dict) else f"group {index + 1}"
            if not self.shape(where, "group", group):
                continue
            self.identifier(where, where)
            if where.lower() in {name.lower() for name in self.groups}:
                self.problem(where, "two groups have the same name")
                continue
            if group["interval"] not in INTERVALS:
                self.problem(where, f"the interval must be one of {' '.join(map(str, INTERVALS))} milliseconds")
            self.groups[where] = []
            for number, data in enumerate(group["blocks"]):
                name = data.get("name", f"{where}, block {number + 1}") if isinstance(data, dict) else f"{where}, block {number + 1}"
                if not self.shape(name, "block", data) or not self.claim(name, name):
                    continue
                if data["type"] not in CATALOG:
                    self.problem(name, f"unknown block type {data['type']}{near(data['type'], CATALOG)}")
                    continue
                self.blocks[name] = Block(name, where, data["type"], data)
                self.groups[where].append(name)
            if not group["blocks"]:
                self.problem(where, "the group has no blocks")

    def ports(self, block, direction):
        return {name: port for name, port in PORTS[self.blocks[block].kind].items() if port.direction == direction}

    def output(self, where, text):
        """The block and the pin of `Block.Pin`, or None after noting what is wrong."""
        name, dot, pin = text.partition(".")
        if not dot or name not in self.blocks:
            self.problem(where, f"there is no {text}{near(name, [*self.blocks, *self.points])}")
        elif pin not in self.ports(name, "output"):
            self.problem(where, f"{name} has no output {pin}. It has {' '.join(self.ports(name, 'output'))}")
        else:
            return name, pin
        return None

    def read_targets(self):
        """The points that show the result of a block. The result has no other place then."""
        for name, data in self.points.items():
            if self.section[name] not in ("values", "outputs"):
                continue
            found = self.output(name, data["from"])
            if not found:
                continue
            if found in self.targets:
                self.problem(name, f"{data['from']} already goes to {self.targets[found]}")
            self.targets.setdefault(found, name)
            self.real[name] = PORTS[self.blocks[found[0]].kind][found[1]].type == "real"
            channel, analog = data.get("channel", ""), self.real[name]
            if channel and analog != channel.startswith("AO"):
                self.problem(name, f"{channel} does not fit {'a number' if analog else 'an on/off value'}")
        for name, data in self.points.items():
            channel = data.get("channel", "")
            if self.section[name] == "sensors" and self.real.get(name) and channel and not channel.startswith("UI"):
                self.problem(name, f"{channel} cannot measure a number")

    def source(self, where, value, port):
        """The source of one input. Notes a problem and returns None when it does not fit."""
        wants = port.type == "real"
        if isinstance(value, bool) or isinstance(value, NUMBER):
            if wants == isinstance(value, bool) or not wants and value not in (0, 1):
                self.problem(where, "this input needs a number" if wants else "this input needs true or false")
            elif wants and (abs(value) > 20_000_000 or Decimal(str(value)) * 100 % 1):
                self.problem(where, "a constant has at most two decimals. Use a setting for a more exact number")
            else:
                return Source(value=float(value) if wants else int(value))
            return None
        if not isinstance(value, str) or not value:
            self.problem(where, "an input is a number, true, false, a name or Block.Pin")
            return None
        previous, text = value.startswith("~"), value.removeprefix("~")
        if "." in text:
            found = self.output(where, text)
            if not found:
                return None
            result, real = Source(None, *found, previous), PORTS[self.blocks[found[0]].kind][found[1]].type == "real"
        elif text in self.points and self.section[text] != "alarms":
            data = self.points[text]
            if text not in self.real:  # its own problem has been noted already
                return None
            found = self.output(where, data["from"]) if "from" in data else None
            result, real = Source(None, *(found or (text, "")), previous), self.real[text]
        else:
            self.problem(where, f"there is no {text}{near(text, [*self.points, *self.blocks])}")
            return None
        if previous and not result.pin:
            self.problem(where, "~ means the previous round of a block. A point does not have one")
        if real != wants:
            self.problem(where, f"{text} is {'a number' if real else 'on/off'}, but the input needs {'a number' if wants else 'on/off'}")
            return None
        return result

    def read_inputs(self):
        self.defaults, self.approximate = [], sorted(b.name for b in self.blocks.values() if b.kind in APPROXIMATE)
        for block in self.blocks.values():
            ports = self.ports(block.name, "input")
            for pin, value in block.data.get("inputs", {}).items():
                where = f"{block.name}.{pin}"
                if pin not in ports:
                    self.problem(where, f"{block.kind} has no input {pin}{near(pin, ports)}")
                elif pin in ALARM_PINS and block.kind.endswith("Alarm"):
                    self.problem(where, "the compiler connects this input to the alarm object")
                elif source := self.source(where, value, ports[pin]):
                    block.inputs[pin] = source
                    self.positive(where, block, pin, source)
            self.defaults += [(f"{block.name}.{pin}", port.default) for pin, port in ports.items() if pin not in block.inputs
                              and not port.optional and not (pin in ALARM_PINS and block.kind.endswith("Alarm"))]
            if not ports.keys() & block.inputs.keys() and any(not port.optional for port in ports.values()) or \
                    block.kind == "Average" and not block.inputs:
                self.problem(block.name, "nothing is connected to the block")

    def positive(self, where, block, pin, source):
        if (block.kind, pin) not in POSITIVE:
            return
        data = self.points.get(source.name, {}) if not source.pin else {}
        lowest = source.value if not source.name else (data.get("limits") or [0])[0] if data else None
        if lowest is not None and lowest <= 0:
            self.problem(where, "this input must stay above zero" + (f". Set the limits of {source.name}" if data else ""))

    def read_order(self):
        """The execution order of each group: every block after the ones whose results it uses."""
        self.order = {}
        for group, names in self.groups.items():
            place, after, waits = {name: i for i, name in enumerate(names)}, defaultdict(set), defaultdict(set)
            for name in names:
                for source in self.blocks[name].inputs.values():
                    if source.pin and source.name in place and source.name != name:
                        first, then = (name, source.name) if source.previous else (source.name, name)
                        after[first].add(then)
                        waits[then].add(first)
                    elif source.name == name and not source.previous:
                        self.problem(name, "the block uses its own result. Mark that input with ~")
            ready, order = [place[name] for name in names if not waits[name]], []
            heapify(ready)
            while ready:  # the order of the design decides when several blocks can be next
                name = names[heappop(ready)]
                order.append(name)
                for then in after[name]:
                    waits[then].discard(name)
                    if not waits[then]:
                        heappush(ready, place[then])
            if len(order) < len(names):
                self.problem(group, "a loop: " + self.loop(waits) + ". Mark one of these inputs with ~ to use the value of "
                                                                    "the previous round")
            self.order[group] = order
        place = {name: (group, i) for group, names in self.order.items() for i, name in enumerate(names)}
        for block in self.blocks.values():
            for pin, source in block.inputs.items():
                if source.name:
                    when = "point"
                    if source.pin and source.name in place and block.name in place:
                        (one, first), (two, then) = place[source.name], place[block.name]
                        when = "other group" if one != two else "same round" if first < then else "previous round"
                    self.links.append(dict(source=str(source).lstrip("~"), target=f"{block.name}.{pin}", when=when))

    @staticmethod
    def loop(waits):
        """The names of one loop among the blocks that still wait for each other."""
        name, path = next(name for name, others in waits.items() if others), []
        while name not in path:
            path.append(name)
            name = min(waits[name])
        path = path[path.index(name):]
        return " → ".join([*reversed(path), path[-1]])

    # Alarms and menus

    def read_alarms(self):
        """Every alarm by name: where it comes from and what the alarm object gets."""
        self.alarms = {}
        for name, data in self.points.items():
            if self.section[name] != "alarms":
                continue
            point = data["from"] if data["from"] in self.points else None
            found = None if point else self.output(name, data["from"])
            if point and self.real.get(point, True) or found and PORTS[self.blocks[found[0]].kind][found[1]].type == "real":
                self.problem(name, "an alarm needs an on/off value")
            values = dict(entry=data.get("entry", 5), leave=data.get("exit", 5), priority=data.get("priority", 1), route=data.get("group", 1))
            self.alarms[name] = data, found or (point, ""), values
        for block in self.blocks.values():
            data, is_alarm = block.data.get("alarm"), block.kind.endswith("Alarm")
            if is_alarm and data is None:
                self.problem(block.name, "an alarm block needs an alarm with a text")
            elif data is not None and not is_alarm:
                self.problem(block.name, f"{block.kind} is not an alarm block")
            elif is_alarm and self.shape(block.name, "alarm", data):
                values = {}
                for key, pin in dict(entry="EntryDelay", leave="ExitDelay", priority="Priority", route="Group").items():
                    source = block.inputs.get(pin) or Source(value=PORTS[block.kind][pin].default)
                    start = self.points.get(source.name, {}).get("value") if source.name else source.value
                    values[key] = int(start or 0) if start is not None else int(PORTS[block.kind][pin].default)
                self.alarms[block.name] = data, (block.name, "AlarmCondition"), values
        for name, (data, _, values) in self.alarms.items():
            for key, low, high in (("entry", 0, 65535), ("leave", 0, 65535), ("priority", 1, 5), ("route", 1, 10)):
                if not low <= values[key] <= high:
                    self.problem(name, f"{'exit' if key == 'leave' else 'group' if key == 'route' else key} must be {low}…{high}")
            shows = data.get("shows")
            if shows is not None and (shows not in self.points or self.section[shows] in ("alarms", "schedules")):
                self.problem(name, f"there is no point {shows}{near(shows, self.points)}")

    def read_pages(self):
        names = {page.get("name") for page in self.pages if isinstance(page, dict)}
        self.linked = set()
        for index, page in enumerate(self.pages):
            where = f"page {page.get('name', index + 1)}" if isinstance(page, dict) else f"page {index + 1}"
            if not self.shape(where, "page", page):
                continue
            self.identifier(where, page["name"])
            for number, row in enumerate(page["rows"], 1):
                place, row = f"{where}, row {number}", dict(point=row) if isinstance(row, str) else row
                if not self.shape(place, "row", row):
                    continue
                kinds = [key for key in ("point", "page", "curve") if key in row]
                if len(kinds) > 1 or not kinds and "text" not in row:
                    self.problem(place, "a row has one point, page or curve, or only a text")
                if "point" in row and row["point"] not in self.points and row["point"] not in self.alarms:
                    self.problem(place, f"there is no point {row['point']}{near(row['point'], [*self.points, *self.alarms])}")
                if "page" in row:
                    self.linked.add(row["page"])
                    if row["page"] not in names:
                        self.problem(place, f"there is no page {row['page']}{near(row['page'], filter(None, names))}")
                if "curve" in row:
                    self.curve(place, row["curve"])
                if "hide" in row and not (len(row["hide"]) == 3 and row["hide"][0] in self.real and row["hide"][1] in ("==", "!=")
                                          and isinstance(row["hide"][2], (*NUMBER, bool))):
                    self.problem(place, "hide is a point, == or != and a value")
        if len(names) < len(self.pages):
            self.problem("pages", "two pages have the same name")

    def curve(self, where, name):
        block = self.blocks.get(name)
        if not block or block.kind != "Curve_5p":
            self.problem(where, f"{name} is not a Curve_5p block")
        elif loose := [pin for pin in CURVE if self.section.get(getattr(block.inputs.get(pin), "name", None)) != "settings"]:
            self.problem(where, f"the curve page needs settings on the inputs {' '.join(loose)} of {name}")


def week(entries, problem):
    """The seven rows of a weekly program from entries like ["mon-fri", "06:00", 1]."""
    days = [{} for _ in DAYS]
    for entry in entries:
        match = isinstance(entry, list) and len(entry) == 3 and re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(entry[1]))
        first, _, last = str(entry[0]).partition("-") if match else ("", "", "")
        first, last = ("mon", "sun") if first == "daily" else (first, last or first)
        if not match or first not in DAYS or last not in DAYS or DAYS.index(first) > DAYS.index(last) or entry[2] not in (0, 1):
            problem(f"{entry} is not a change like [\"mon-fri\", \"06:00\", true]")
            continue
        for day in days[DAYS.index(first):DAYS.index(last) + 1]:
            time = int(match[1]), int(match[2])
            if time in day:
                problem(f"two changes on the same day at {entry[1]}")
            day[time] = int(entry[2])
    return [model.changes(*((*time, value) for time, value in sorted(day.items())), letter=ON_OFF) for day in days]


@dataclass
class Application:
    """The files of a compiled design, and where each name is: a point, `Block.Pin` or an alarm."""
    design: Design
    files: dict
    device: object
    names: dict
    package: object

    def report(self):
        design, objects = self.design, self.device.objects
        settings = [(name, data) for name, data in design.points.items() if design.section[name] in ("settings", "schedules")]
        return dict(
            name=design.name, title=design.title, language=self.package.language, draft=self.package.draft,
            objects=base.describe(self.package, self.device), blocks=len(design.blocks),
            order=design.order, links=Counter(link["when"] for link in design.links),
            previous=[f"{link['source']} → {link['target']}" for link in design.links if link["when"] == "previous round"],
            defaults={where: value for where, value in design.defaults},
            preliminary={name: data.get("note", "") for name, data in settings if data.get("preliminary", True)},
            approximate=design.approximate, unused=self.unused(),
            channels={name: dict(channel=data["channel"], signal=data.get("signal", ""), enabled=False)
                      for name, data in design.points.items() if "channel" in data},
            physical_pins=physical_pins(self.device),
            registers={name: dict(address=row[3], count=row[5], scale=row[9], write=bool(row[10]))
                       for row in self.device.mapping for name in [self.point_names.get(row[0])] if name and row[8] in (85, 100000)},
            ids={name: oid for name, (oid, _) in self.names.items() if oid in objects})

    @property
    def point_names(self):
        return {oid: name for name, (oid, _) in self.names.items() if "." not in name}

    def unused(self):
        """Blocks whose results nothing uses."""
        used = {link["source"].split(".")[0] for link in self.design.links} | {block for block, _ in self.design.targets} | \
            {source[0] for _, source, _ in self.design.alarms.values()}
        return sorted(self.design.blocks.keys() - used)


class Builder:
    """Writes the objects of a checked design into a package."""

    def __init__(self, design, package):
        self.design, self.p, self.names = design, package, {}
        self.next = dict(FIRST_ID) | {131: SOFT_START}

    def new(self, kind):
        self.next[kind] += 1
        return self.next[kind] - 1

    def build(self):
        for name, data in self.design.points.items():
            self.point(name, data)
        for name, block in self.design.blocks.items():
            for pin, port in self.design.ports(name, "output").items():
                target = self.design.targets.get((name, pin))
                label = f"{name}.{pin}"
                self.names[label] = self.names[target] if target else (self.soft(block, pin, port, 0), 85)
        for name, alarm in self.design.alarms.items():
            self.alarm(name, *alarm)
        for data in self.design.data["groups"]:
            group = self.p.group(data["name"], data["interval"])
            for name in self.design.order[data["name"]]:
                self.block(group, self.design.blocks[name])
        self.menus()
        self.registers()

    # Points

    def point(self, name, data):
        section, p = self.design.section[name], self.p
        if section == "alarms":
            return
        if section == "schedules":
            oid, default = self.new(17), int(data.get("default", 0))
            p.add("schedule", oid, name, folder="processobjects", persistent=1, texts=[data["text"]], value=(ON_OFF, default),
                  schedule_default=(ON_OFF, default), week=week(data["week"], None),
                  special_days=[model.changes((0, 0, default), letter=ON_OFF)] * 7)
        else:
            real, options = self.design.real[name], {}
            if real:
                low, high = data.get("limits") or (-1000, 1000)
                options = dict(unit=data.get("unit", ""), minimum=low, maximum=high, increment=data.get("step", 0.5))
            oid = self.new(2 if real else 5)
            kept = section == "settings"
            p.put(dict(sensors="sensor", settings="setting", values="value", outputs="output")[section], Record.setting(
                oid, name.encode(), float(data.get("value", 0)) if real else int(data.get("value", 0)), p.text(data["text"]).encode(),
                calculated=not kept, **options))
        self.names[name] = oid, 85

    def soft(self, block, pin, port, value, kept=False):
        """An internal point of a block pin: a result or a constant."""
        oid = self.new(131)
        self.p.put("constant" if port.direction == "input" else "result", Record.softpoint(
            oid, f"{block.group}.{block.name}.{pin}".encode(), 8 if port.type == "real" else 29, value, field140=int(kept)), block.group)
        return oid

    def alarm(self, name, data, source, values):
        block, pin = source
        group = self.design.blocks[block].group if pin else None
        shows = self.names[data["shows"]][0] if "shows" in data else 0
        oid = self.new(9)
        self.p.alarm(oid, f"{group}.{name}" if group else name, data["text"], reference(self.names[f"{block}.{pin}" if pin else block][0]),
                     shows=shows, category=data.get("category", 0), group=group, **values)
        self.names[name] = oid, EVENT

    def block(self, group, block):
        wires, ports, alarm = {}, PORTS[block.kind], block.name in self.design.alarms
        # The original projects connect every input that a block needs, so its default is also written as a constant.
        given = {pin: Source(value=port.default) for pin, port in self.design.ports(block.name, "input").items()
                 if not port.optional and not (alarm and pin in ALARM_PINS)}
        for pin, source in (given | block.inputs).items():
            if not source.name:
                value = source.value if ports[pin].type == "real" else int(source.value)
                wires[pin] = self.soft(block, pin, ports[pin], value, kept=alarm and pin in ALARM_SETTINGS), 85
                self.names[f"{block.name}.{pin}"] = wires[pin]
            else:
                wires[pin] = self.names[f"{source.name}.{source.pin}" if source.pin else source.name]
        for pin in self.design.ports(block.name, "output"):
            wires[pin] = self.names[f"{block.name}.{pin}"]
        if alarm:
            wires |= {pin: (self.names[block.name][0], prop) for pin, prop in ALARM_PINS.items()}
        self.p.block(group, f"{block.group}.{block.name}", block.kind, wires)

    # Menus and Modbus map

    def row(self, name, text=None, **options):
        """A row of a menu page for one point of the design."""
        p, design = self.p, self.design
        if name in design.alarms:
            data, _, _ = design.alarms[name]
            return p.alarm_row(self.names[name][0], text or data["text"], self.numbers.get(name))
        data, section, oid = design.points[name], design.section[name], self.names[name][0]
        text = text or data["text"]
        if section == "schedules":
            return base.VIEW + self.numbers[name], 0, text, p.schedule_rows(oid, self.state_names(data))[1]
        edit = section in ("settings", "sensors")
        if design.real[name] and "states" not in data:
            options |= dict(unit=data.get("unit"), decimals=decimals(data))
            if data.get("limits"):
                options["limits"] = [int(n) if n == int(n) else n for n in data["limits"]]
        else:
            options["states"] = self.state_names(data)
        if not edit:
            options["manual"] = 3
        return p.point(oid, text, edit=edit, **options)

    @staticmethod
    def state_names(data):
        return {int(number): text for number, text in data.get("states", {}).items()} or base.ON_OFF

    def menus(self):
        """The pages of the design, one for each schedule and alarm block, and the links from the base."""
        design, p = self.design, self.p
        pages = [page["name"] for page in design.pages]
        schedules = [name for name in design.points if design.section[name] == "schedules"]
        alarms = [name for name in design.alarms if name in design.blocks]
        self.numbers = {name: FIRST_PAGE + i for i, name in enumerate([*pages, *schedules, *alarms])}
        count = FIRST_PAGE + len(self.numbers)
        for page in design.pages:
            rows = []
            for row in page["rows"]:
                row = dict(point=row) if isinstance(row, str) else row
                options = dict(level=row["level"]) if "level" in row else {}
                if "hide" in row:
                    name, sign, value = row["hide"]
                    options["hide"] = self.names[name][0], 85, 0 if sign == "==" else 5, int(value) if value == int(value) else value
                if "point" in row:
                    rows.append(self.row(row["point"], row.get("text"), **options))
                elif "page" in row:
                    title = next(other["title"] for other in design.pages if other["name"] == row["page"])
                    rows.append(p.link(self.numbers[row["page"]], row.get("text", title)))
                elif "curve" in row:
                    number, count = count, count + 1
                    self.curve(number, row["curve"], row.get("text", "Heating curve|Säätökäyrä"))
                    rows.append((base.VIEW + number, 0, row.get("text", "Heating curve|Säätökäyrä"), base.layout(PT=4, DS=0, IN="presetcontrol")))
                else:
                    rows.append(p.heading(row["text"]))
            p.page(self.numbers[page["name"]], page["name"], page["title"], rows)
        for name in schedules:
            data = design.points[name]
            p.page(self.numbers[name], name, data["text"], p.schedule_rows(self.names[name][0], self.state_names(data))[0])
        for name in alarms:
            self.alarm_page(name)
        p.pages[31]["rows"][:0] = [p.link(self.numbers[page["name"]], page["title"]) for page in design.pages if page["name"] not in design.linked]
        p.pages[20]["rows"] += [self.row(name) for name in design.alarms]
        for title, section in (("Sensors, simulated|Anturit, simuloitu", "sensors"), ("Outputs, not connected|Lähdöt, ei kytketty", "outputs")):
            rows = [self.row(name) for name in design.points if design.section[name] == section]
            if rows:
                p.page(count, section.capitalize(), title, rows)
                p.pages[30]["rows"].append(p.link(count, title))
                count += 1

    def curve(self, number, name, title):
        """The page of the display's own curve editor. Its rows have a fixed order."""
        rows = []
        for pin in CURVE:
            setting = self.design.blocks[name].inputs[pin].name
            limits = (-50, 50) if pin.startswith("In") else (0, 100)
            rows.append(self.p.point(self.names[setting][0], CURVE_TEXTS[pin], edit=True, limits=limits))
        self.p.page(number, name, title, rows)

    def alarm_page(self, name):
        """The settings of an alarm block: what is a constant or a setting in the design can be changed here."""
        block, rows, p = self.design.blocks[name], [], self.p
        for pin, label in ALARM_SETTINGS.items():
            source = block.inputs.get(pin)
            if source is None or source.pin or source.name and self.design.section[source.name] != "settings":
                continue
            if source.name:
                rows.append(self.row(source.name))
                continue
            states = dict(Enable=base.ON_OFF, Priority=base.ALARM_PRIORITIES, Group=ALARM_GROUPS).get(pin)
            rows.append(p.point(self.names[f"{name}.{pin}"][0], label, edit=True, states=states, unit="s" if pin.endswith("Delay") else None))
        p.page(self.numbers[name], name, block.data["alarm"]["text"], rows)

    def registers(self):
        design, seen = self.design, Counter()
        for name, (oid, _) in self.names.items():
            if "." in name:
                continue
            section = "alarms" if name in design.alarms else design.section[name]
            data = design.alarms[name][0] if section == "alarms" else design.points[name]
            size = REGISTERS.get(section, 2)
            address = data.get("register", FIRST_REGISTER[section] + size * seen[section])
            seen[section] += 1
            if section == "alarms":
                self.p.register(address, oid, 100000)
            elif section == "schedules":
                base.schedule_map(self.p, oid, address)
            else:
                write, real = section in ("sensors", "settings"), design.real[name]
                self.p.register(address, oid, count=2 if real else 1, signed=real, scale=10 if real and decimals(data) else 1, write=write)


def decimals(data):
    return int(data.get("step", 0.5) < 1)


def physical_pins(device):
    return sum(bool(oid) and oid >> 22 in base.PHYSICAL for _, _, _, oid, _, _ in device.pins)


def compile_design(data, *, language="en", own=None, unit=1, libraries=None):
    """Compile a design to the files of an application. Without the `own` objects of a backup it is a draft."""
    design = data if isinstance(data, Design) else Design(data)
    package = base.base(language, own=own, unit=unit, libraries=libraries)
    builder = Builder(design, package)
    builder.build()
    files, device = package.build()
    neutral_outputs(device, initialize=False)
    require(not physical_pins(device), "a block uses a physical channel")
    return Application(design, files, device, builder.names, package)


class Trial:
    """A compiled design on simulated time, with the names of the design."""

    def __init__(self, application, start=START, *, models=True):
        self.names, self.design = application.names, application.design
        self.simulation = Simulation(application.files, start, models=models)

    def read(self, name):
        # A plant trial reads these points every second. Only fuzzy-match an unknown name.
        if name not in self.names:
            raise ValueError(f"there is no {name}{near(name, self.names)}")
        return self.simulation.read(*self.names[name])

    def write(self, name, value, status=0):
        """Give a sensor, a setting or a schedule a new value. The status tells about a sensor fault."""
        section = self.design.section.get(name)
        require(section in ("sensors", "settings", "schedules"), f"{name} is not a sensor, a setting or a schedule")
        oid, _ = self.names[name]
        if section == "schedules":
            self.simulation.schedules[oid].manual = value is not None
            self.simulation.minute = None  # let the weekly program decide again at once
        if value is not None:
            self.simulation.write(oid, float(value) if self.design.real[name] else int(value), status=status)

    def acknowledge(self, name):
        self.simulation.write(self.names[name][0], 1, prop=632)

    def active(self):
        """The names of the active alarms."""
        return [name for name in self.design.alarms if self.read(name)]

    def run(self, seconds):
        self.simulation.run(seconds)
        return self


def save(application, output):
    """Write the compiled files and their report to a new folder and read them back."""
    output = Path(output)
    output.mkdir(mode=0o700, parents=True)
    root = output / "Device"
    for path, data in application.files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    for path in model.application_dirs(list(application.design.groups)):
        (root / path).mkdir(parents=True, exist_ok=True)
    require(read_files(root)[0] == application.files, "failed to read back the generated files")
    report = application.report() | dict(generated=application.device.audit(), design=application.design.data)
    (output / "build.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def parse(text):
    return json.loads(text, object_pairs_hook=unique_keys)


def load(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def dumps(design):
    """The text of a design file: one line for each point, block and menu row, so that changes are easy to compare."""
    def line(value):
        return json.dumps(value, ensure_ascii=False)

    parts = []
    for key, value in design.items():
        if isinstance(value, dict) and value:
            text = "{\n" + ",\n".join(f"    {line(name)}: {line(item)}" for name, item in value.items()) + "\n  }"
        elif key in ("groups", "pages") and value:
            inner, items = "blocks" if key == "groups" else "rows", []
            for item in value:
                first = "".join(f"{line(k)}: {line(v)}, " for k, v in item.items() if k != inner)
                rows = ",\n".join(f"      {line(row)}" for row in item[inner])
                items.append(f"    {{{first}{line(inner)}: [" + (f"\n{rows}\n    " if rows else "") + "]}")
            text = "[\n" + ",\n".join(items) + "\n  ]"
        else:
            text = line(value)
        parts.append(f"  {line(key)}: {text}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def value(text):
    return dict(true=1.0, false=0.0, on=1.0, off=0.0).get(text.lower()) if text.isalpha() else float(text)


def main():
    parser = argparse.ArgumentParser(description="Check, simulate and compile the design of a whole Ouflex application on this computer.")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="check the design and print what it becomes").add_argument("design")
    trial = commands.add_parser("run", help="run the design on simulated time")
    trial.add_argument("design")
    trial.add_argument("--start", type=datetime.fromisoformat, default=START, help="date and time of the first moment")
    trial.add_argument("--seconds", type=float, default=600)
    trial.add_argument("--every", type=float, default=60)
    trial.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="value of a sensor, setting or schedule")
    trial.add_argument("--show", action="append", default=[], metavar="NAME", help="point or Block.Pin to print")
    build = commands.add_parser("compile", help="write the files of the application for one controller")
    for name in ("design", "backup", "output"):
        build.add_argument(name)
    build.add_argument("--libraries", type=Path, help="Device folder with the block libraries, if the backup lacks some")
    build.add_argument("--words", type=Path, help="Device folder whose display language is used")
    build.add_argument("--language", choices=("en", "fi"), default="en")
    build.add_argument("--unit", type=int, default=1, help="Modbus unit ID")
    args = parser.parse_args()
    try:
        data = load(args.design)
        if args.action == "check":
            print(json.dumps(compile_design(data).report(), indent=2, ensure_ascii=False))
        elif args.action == "run":
            test = Trial(compile_design(data), args.start)
            for item in args.set:
                name, _, text = item.partition("=")
                test.write(name, value(text))
            for step in range(1, round(args.seconds / args.every) + 1):
                test.run(args.every)
                print(json.dumps(dict(second=step * args.every, **{name: test.read(name) for name in args.show}, alarms=test.active())))
        else:
            backup = read_files(args.backup)[0]
            words = read_files(args.words)[0] if args.words else None
            libraries = read_files(args.libraries)[0] if args.libraries else backup
            application = compile_design(data, language=args.language, own=base.kept_objects(backup, words), unit=args.unit, libraries=libraries)
            report = save(application, args.output)
            print(json.dumps({key: report[key] for key in ("name", "blocks", "objects", "physical_pins", "unused")}, indent=2, ensure_ascii=False))
    except DesignError as error:
        parser.exit(1, "".join(f"{where}: {message}\n" for where, message in error.problems))
    except (OSError, ValueError, LookupError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
