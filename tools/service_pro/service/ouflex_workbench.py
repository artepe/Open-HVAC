"""The engineering session of Studio: edit, check, simulate, compile and compare Ouflex applications on this computer.

Studio starts one process and writes one JSON request on each line. Every answer is one line. The session keeps the
design and its history, because the order of the parts in a design decides the registers and object IDs.
Nothing here opens a network connection.
"""

import copy
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

if __name__ == "__main__":
    # Studio launches the bundled Python with -I, so only add our own installation directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ouflex_app as app
import ouflex_base as base
import ouflex_model as model
from ouflex_blocks import ALARM_PINS, APPROXIMATE, CATALOG, PORTS, PREFIX, SENSOR_FAULT
from ouflex_model import Record, digest, require
from ouflex_package import build_package, starts
from ouflex_plant import Plant, fits
from ouflex_runtime import Simulation

WIDTH, HEAD, ROW, GAP = 212, 46, 20, 28  # measures of a block on the canvas, the same as in StudioDesign.swift
HISTORY = 200
NEW = dict(sensors=dict(value=0, unit="", enabled=False), settings=dict(value=0, preliminary=True, note=""), values={},
           outputs=dict(enabled=False), alarms=dict(entry=5, exit=5, priority=3, group=1),
           schedules=dict(week=[["mon-fri", "06:00", True], ["mon-fri", "22:00", False]], preliminary=True))
CLASS = {0: "Analog input", 1: "Analog output", 2: "Analog value", 3: "Digital input", 4: "Digital output", 5: "On/off value",
         8: "Device", 9: "Alarm", 16: "Program", 17: "Schedule", 29: "Menu page", 128: "Serial port", 131: "Internal point",
         132: "User", 133: "Log", 134: "Ethernet port", 135: "Text message settings", 136: "Service", 137: "BACnet port",
         138: "Relay group", 140: "Bus", 141: "Bus", 142: "Bus"}
OPEN = {2, 5, 9, 16, 17, 29, 131}  # classes whose values may be shown. The others can hold codes and addresses
MENU_UNITS = {str(number): unit for unit, number in base.MENU_UNITS.items()}

PARTS = {85: "value", 81: "out of service", 87: "manual control", 604: "week", 588: "special days", 543: "exceptions", 100000: "alarm state",
         56: "date", 57: "time", 671: "total memory", 672: "free memory", 673: "open files", 674: "restarts of the I/O card",
         675: "acknowledge all alarms", 632: "acknowledge an alarm by its number", 688: "acknowledge a transfer by its number"}  # what a register shows


def unique(name, taken):
    """A name that is not in use: Sum, Sum2, Sum3…"""
    taken, stem = {other.lower() for other in taken}, re.sub(r"\d+$", "", name) or name
    if name.lower() not in taken:
        return name
    number = 2
    while f"{stem}{number}".lower() in taken:
        number += 1
    return f"{stem}{number}"


class Editor:
    """The changes that an editor can make to the data of a design. Each method is one change."""

    def __init__(self, data):
        self.data = data

    @property
    def blocks(self):
        return {block["name"]: block for group in self.data["groups"] for block in group["blocks"]}

    @property
    def points(self):
        return {name: data for section in app.SECTIONS for name, data in self.data.get(section, {}).items()}

    def group(self, name):
        found = [group for group in self.data["groups"] if group["name"] == name]
        require(found, f"there is no group {name}")
        return found[0]

    def page(self, name):
        found = [page for page in self.data.get("pages", []) if page["name"] == name]
        require(found, f"there is no page {name}")
        return found[0]

    def part(self, name):
        found = self.blocks.get(name) or self.points.get(name)
        require(found is not None, f"there is no {name}")
        return found

    def add_block(self, type, group, x=None, y=None, name=None):
        require(type in CATALOG, f"unknown block type {type}")
        name = unique(name or type, {**self.blocks, **self.points})
        block = dict(name=name, type=type, inputs={})
        if type.endswith("Alarm"):
            block["alarm"] = dict(text=name)
        if x is not None:
            block |= dict(x=round(x), y=round(y))
        self.group(group)["blocks"].append(block)
        return name

    def add_point(self, section, source=None, binary=False, name=None):
        require(section in NEW, f"there is no section {section}")
        require((source is None) == (section not in ("values", "outputs", "alarms")), "a result needs the output of a block")
        name = unique(name or section.rstrip("s").capitalize(), {**self.blocks, **self.points})
        data = dict(text=name) | copy.deepcopy(NEW[section])
        if source:
            data["from"] = source
        elif binary:
            data["value"] = False
            data.pop("unit", None)
        self.data.setdefault(section, {})[name] = data
        return name

    def set(self, name, key, value=None):
        """Change one property of a point or a block. Nothing as the value takes the property away."""
        self.change(self.part(name), key, value)

    def set_design(self, key, value=None):
        require(key in ("name", "title", "note"), f"the design has no {key}")
        self.change(self.data, key, value)

    def set_group(self, name, key, value=None):
        require(key in ("interval", "note"), f"a group has no {key}")
        self.change(self.group(name), key, value)

    def set_page(self, name, key, value=None):
        require(key in ("title", "rows"), f"a page has no {key}")
        self.change(self.page(name), key, value)

    @staticmethod
    def change(place, key, value):
        *path, last = key.split(".")
        for step in path:
            place = place.setdefault(step, {})
        if value is None:
            place.pop(last, None)
        else:
            place[last] = value

    def connect(self, target, source=None):
        """Give an input of a block its source: a name, Block.Pin, ~Block.Pin or a constant. Nothing disconnects it."""
        name, _, pin = target.partition(".")
        require(name in self.blocks, f"there is no block {name}")
        self.change(self.blocks[name].setdefault("inputs", {}), pin, source)

    def rename(self, name, new):
        """Rename a point or a block and everything that refers to it."""
        require(name in self.blocks or name in self.points, f"there is no {name}")
        require(new.lower() == name.lower() or unique(new, {**self.blocks, **self.points}) == new, f"the name {new} is in use")

        def renamed(text):
            match = re.fullmatch(r"(~?)(\w+)(\..+)?", text) if isinstance(text, str) else None
            return f"{match[1]}{new}{match[3] or ''}" if match and match[2] == name else text

        for section in app.SECTIONS:
            if section in self.data:
                self.data[section] = {new if key == name else key: data for key, data in self.data[section].items()}
        for block in self.blocks.values():
            block["inputs"] = {pin: renamed(source) for pin, source in block.get("inputs", {}).items()}
            if "shows" in block.get("alarm", {}):
                block["alarm"]["shows"] = renamed(block["alarm"]["shows"])
            block["name"] = renamed(block["name"])
        for data in self.points.values():
            data |= {key: renamed(data[key]) for key in ("from", "shows") if key in data}
        for page in self.data.get("pages", []):
            for index, row in enumerate(page["rows"]):
                if isinstance(row, str):
                    page["rows"][index] = renamed(row)
                else:
                    row |= {key: renamed(row[key]) for key in ("point", "curve") if key in row}
                    if "hide" in row:
                        row["hide"][0] = renamed(row["hide"][0])

    def rename_group(self, name, new):
        require(all(group["name"].lower() != new.lower() for group in self.data["groups"] if group["name"] != name), f"the name {new} is in use")
        self.group(name)["name"] = new

    def rename_page(self, name, new):
        self.page(name)["name"] = new
        for page in self.data["pages"]:
            for row in page["rows"]:
                if isinstance(row, dict) and row.get("page") == name:
                    row["page"] = new

    def remove(self, names):
        """Remove blocks and points with the wires and menu rows that lead to them."""
        names = set(names)
        for group in self.data["groups"]:
            group["blocks"] = [block for block in group["blocks"] if block["name"] not in names]
        for section in app.SECTIONS:
            for name in names & self.data.get(section, {}).keys():
                del self.data[section][name]

        def leads(source):
            return isinstance(source, str) and source.lstrip("~").partition(".")[0] in names

        for block in self.blocks.values():
            block["inputs"] = {pin: source for pin, source in block.get("inputs", {}).items() if not leads(source)}
        for data in [*self.points.values(), *(block["alarm"] for block in self.blocks.values() if "alarm" in block)]:
            if data.get("shows") in names:
                del data["shows"]
        for page in self.data.get("pages", []):
            page["rows"] = [row for row in page["rows"] if (row if isinstance(row, str) else row.get("point", row.get("curve"))) not in names]
            for row in page["rows"]:
                if isinstance(row, dict) and row.get("hide", [None])[0] in names:
                    del row["hide"]

    def duplicate(self, names):
        """Copy blocks. A wire between two of them leads to the copy, and the others keep their source."""
        copies, blocks = {}, self.blocks
        for group in self.data["groups"]:
            for block in [block for block in group["blocks"] if block["name"] in names]:
                copies[block["name"]] = new = copy.deepcopy(block)
                new["name"] = unique(block["name"], [*blocks, *self.points, *(c["name"] for c in copies.values() if c is not new)])
                if "x" in new:
                    new |= dict(x=new["x"] + 30, y=new["y"] + 30)
                group["blocks"].append(new)
        for new in copies.values():
            for pin, source in new.get("inputs", {}).items():
                match = re.fullmatch(r"(~?)(\w+)(\..+)", source) if isinstance(source, str) else None
                if match and match[2] in copies:
                    new["inputs"][pin] = match[1] + copies[match[2]]["name"] + match[3]
        return [new["name"] for new in copies.values()]

    def move(self, places):
        blocks = self.blocks
        for name, (x, y) in places.items():
            blocks[name] |= dict(x=round(x), y=round(y))

    def regroup(self, names, group):
        moved = [self.blocks[name] for name in names]
        target = self.group(group)
        for other in self.data["groups"]:
            other["blocks"] = [block for block in other["blocks"] if block["name"] not in names]
        target["blocks"] += moved

    def add_group(self, name="Group", interval=1000):
        name = unique(name, [group["name"] for group in self.data["groups"]])
        self.data["groups"].append(dict(name=name, interval=interval, blocks=[]))
        return name

    def remove_group(self, name):
        group = self.group(name)
        self.remove([block["name"] for block in group["blocks"]])
        self.data["groups"].remove(group)

    def add_page(self, name="Page", title=None):
        name = unique(name, [page["name"] for page in self.data.setdefault("pages", [])])
        self.data["pages"].append(dict(name=name, title=title or name, rows=[]))
        return name

    def remove_page(self, name):
        self.data["pages"].remove(self.page(name))
        for page in self.data["pages"]:
            page["rows"] = [row for row in page["rows"] if isinstance(row, str) or row.get("page") != name]


def shown(block, ports):
    """The inputs that a block shows: what it needs and what is connected."""
    alarm, given = block.kind.endswith("Alarm"), block.data.get("inputs", {})
    return [name for name, port in ports.items() if port.direction == "input" and (name in given or not port.optional)
            and not (alarm and name in ALARM_PINS)]


def left_out(block, ports):
    """The optional inputs that a block does not show, because nothing is connected to them."""
    alarm, given = block.kind.endswith("Alarm"), block.data.get("inputs", {})
    return [name for name, port in ports.items() if port.direction == "input" and port.optional and name not in given
            and not (alarm and name in ALARM_PINS)]


def arrange(design, group):
    """Places for the blocks of a group: columns in the direction of the wires, connected blocks side by side."""
    names = design.order.get(group) or design.groups[group]
    names = [*names, *(name for name in design.groups[group] if name not in names)]
    before, after, column = {}, defaultdict(list), {}
    for name in names:
        before[name] = [s.name for s in design.blocks[name].inputs.values() if s.pin and s.name in names and s.name != name and not s.previous]
        for source in before[name]:
            after[source].append(name)
        column[name] = 1 + max((column[source] for source in before[name] if source in column), default=-1)
    for name in reversed(names):  # a block that begins a chain goes next to the first block that uses it
        if after[name]:
            column[name] = max(column[name], min(column[then] for then in after[name]) - 1)
    places, height = {}, {}
    for name in names:
        block, ports = design.blocks[name], PORTS[design.blocks[name].kind]
        rows = sum(port.direction == "output" for port in ports.values()) + len(shown(block, ports)) + bool(left_out(block, ports))
        height[name] = HEAD + ROW * rows + 8
    for index in sorted(set(column.values())):
        level, bottom = [], 0
        for name in (name for name in names if column[name] == index):
            near = [places[source][1] + height[source] / 2 for source in before[name] if source in places]
            level.append((sum(near) / len(near) - height[name] / 2 if near else -1, name))
        for wanted, name in sorted(level, key=lambda item: item[0]):
            places[name] = [40 + index * (WIDTH + 90), max(bottom + GAP, round(wanted))]
            bottom = places[name][1] + height[name]
    return places


class Workbench:
    """One open design with its history and its trial."""

    def __init__(self):
        self.past, self.future, self.saved = [], [], None
        self.trial = self.plant = self.application = self.view = self.failure = None
        self.held = {}  # sensors that the user holds at a value, or at None for a sensor fault
        self.load(dict(schema=3, name="Application", title="Application", groups=[dict(name="Main", interval=1000, blocks=[])]))

    def answer(self, request):
        action = request.pop("action")
        require(not action.startswith("_") and action in ACTIONS, f"unknown action {action}")
        return getattr(self, action)(**request)

    # The design

    def catalog(self):
        """The block library and the choices of the editor."""
        def ports(name, direction):
            return [dict(name=p.name, type=p.type, default=p.default, optional=p.optional) for p in PORTS[name].values()
                    if p.direction == direction and not (name.endswith("Alarm") and p.name in ALARM_PINS)]

        return dict(blocks=[dict(name=name, group=entry["group"], text=entry["text"], notes=entry["notes"], exact=name not in APPROXIMATE,
                                 inputs=ports(name, "input"), outputs=ports(name, "output")) for name, entry in CATALOG.items()],
                    units=list(filter(None, model.UNITS)), inputs=list(base.INPUTS.values()), outputs=list(base.OUTPUTS.values()),
                    intervals=app.INTERVALS, measures=dict(width=WIDTH, head=HEAD, row=ROW))

    def load(self, data):
        self.data = data
        self.check()
        for group in self.view.groups:
            self.place(group)
        self.check()

    def place(self, group, again=False):
        """Give a group of blocks its places if some of them have none."""
        blocks = [self.view.blocks[name].data for name in self.view.groups[group]]
        if again or any("x" not in block or "y" not in block for block in blocks):
            Editor(self.data).move(arrange(self.view, group))

    def check(self):
        self.trial = self.plant = self.application = self.failure = None
        self.held = {}
        self.view = app.Design(self.data, strict=False)
        if not self.view.problems:
            try:
                self.application = app.compile_design(self.view)
            except ValueError as error:
                self.failure = str(error)

    def open(self, text):
        """Open the text of a design file."""
        data = app.parse(text)
        require(isinstance(data, dict) and data.get("schema") == 3 and isinstance(data.get("groups"), list), "this is not a design of schema 3")
        app.dumps(data)  # a file that cannot be written again is refused before anything is lost
        self.load(data)
        self.past, self.future, self.saved = [], [], app.dumps(self.data)
        return self.state()

    def mark_saved(self):
        self.saved = app.dumps(self.data)
        return self.state()

    def edit(self, op, **values):
        """Make one change. A change that cannot be made leaves everything as it was."""
        require(op in EDITS, f"unknown change {op}")
        before, old = app.dumps(self.data), self.view.problems
        data = app.parse(before)
        made = getattr(Editor(data), op)(**values)
        if op == "connect":
            new = [text for where, text in app.Design(data, strict=False).problems if where == values["target"] and (where, text) not in old]
            require(not new, "; ".join(new))
        self.data = data
        self.check()
        self.past = [*self.past, before][-HISTORY:]
        self.future = []
        return self.state() | dict(made=made)

    def tidy(self, group):
        """Arrange the blocks of a group by their wires."""
        before = app.dumps(self.data)
        self.place(group, again=True)
        self.past, self.future = [*self.past, before][-HISTORY:], []
        return self.state()

    def undo(self, redo=False):
        source, target = (self.future, self.past) if redo else (self.past, self.future)
        require(source, "there is nothing to redo" if redo else "there is nothing to undo")
        target.append(app.dumps(self.data))
        self.data = app.parse(source.pop())
        self.check()
        return self.state()

    def state(self):
        text = app.dumps(self.data)
        problems = [dict(where=where, message=message) for where, message in self.view.problems]
        if self.failure:
            problems.append(dict(where="design", message=self.failure))
        return dict(name=self.data.get("name", ""), title=self.data.get("title", ""), note=self.data.get("note", ""), text=text,
                    changed=text != self.saved, undo=bool(self.past), redo=bool(self.future), problems=problems, groups=self.groups(),
                    points=[dict(name=name, section=section, data=data, real=self.view.real.get(name)) for section in app.SECTIONS
                            for name, data in self.data.get(section, {}).items() if isinstance(data, dict)],
                    pages=self.data.get("pages", []), summary=self.summary(), plant=not problems and fits(self.view))

    def groups(self):
        when = {link["target"]: link for link in self.view.links}
        result = []
        for group in self.data["groups"]:
            if not isinstance(group, dict):
                continue
            name, blocks = group.get("name", ""), []
            order = {block: i for i, block in enumerate(self.view.order.get(name, []), 1)}
            for data in group.get("blocks", []):
                if not isinstance(data, dict):
                    continue
                block = self.view.blocks.get(data.get("name"))
                view = {key: data.get(key, "") for key in ("name", "type", "note")} | dict(
                    x=data.get("x", 40), y=data.get("y", 40), order=order.get(data.get("name"), 0), alarm=data.get("alarm"), inputs=[], outputs=[])
                if block and block.group == name:
                    ports = PORTS[block.kind]
                    view |= dict(inputs=[self.wire(block, ports[pin], when) for pin in shown(block, ports)],
                                 hidden=left_out(block, ports),
                                 outputs=[dict(pin=pin, type=port.type, point=self.view.targets.get((block.name, pin)))
                                          for pin, port in ports.items() if port.direction == "output"])
                blocks.append(view)
            result.append(dict(name=name, interval=group.get("interval", 0), note=group.get("note", ""), blocks=blocks))
        return result

    def wire(self, block, port, when):
        """One input: how it is written in the design, which output it comes from and when that was worked out."""
        given, link = block.data.get("inputs", {}), when.get(f"{block.name}.{port.name}")
        text = given.get(port.name, bool(port.default) if port.type == "binary" else port.default)
        kind = "default" if port.name not in given else link["when"] if link else "constant" if port.name in block.inputs else "wrong"
        return dict(pin=port.name, type=port.type, text=text if isinstance(text, str) else json.dumps(text).removesuffix(".0"), kind=kind,
                    source=link["source"] if link else None)

    def summary(self):
        if not self.application:
            return None
        report = self.application.report()
        return dict(blocks=report["blocks"], objects=len(self.application.device.objects), registers=report["objects"]["registers"],
                    pages=report["objects"]["pages"], links=report["links"], previous=report["previous"], defaults=len(report["defaults"]),
                    preliminary=len(report["preliminary"]), unused=report["unused"], approximate=report["approximate"],
                    physical=report["physical_pins"], warnings=report["objects"]["beyond"])

    # The generated application

    def compiled(self):
        require(self.application, "correct the problems of the design first")
        return self.application

    def objects(self):
        """Every generated object, for the list of the editor."""
        application = self.compiled()
        found, names = base.references(application.device), application.point_names
        return [dict(id=oid, kind=CLASS.get(oid >> 22, str(oid >> 22)), role=application.package.roles[oid], name=obj.name.decode(),
                     point=names.get(oid, ""), path=application.package.paths[oid].rpartition("/")[0], text=display_text(obj),
                     used=", ".join(found.get(oid, []))) for oid, obj in sorted(application.device.objects.items())]

    def registers(self):
        """The Modbus map with a readable form for each row."""
        application, rows = self.compiled(), []
        names, objects, roles = application.point_names, application.device.objects, application.package.roles
        for oid, _, _, address, _, count, _, signed, prop, scale, write in sorted(application.device.mapping, key=lambda row: row[3]):
            form = f"{count} registers" if count > 2 else ("signed " if signed else "") + ("32 bits, high word first" if count == 2 else "16 bits")
            whole = oid in (0, base.DEVICE)
            rows.append(dict(address=address, count=count, form=form + (f", × {scale}" if scale > 1 else ""), write=bool(write), object=oid,
                             property=prop, name="Controller" if whole else names.get(oid) or objects[oid].name.decode(),
                             role="controller" if whole else roles[oid], what=PARTS.get(prop, ""),
                             text="" if whole else display_text(objects[oid]), unit=application.device.unit))
        return rows

    def screen(self, number=base.VIEW + 31):
        """One menu page as the display would show it, read from the finished files, with the values of the trial."""
        objects = self.compiled().device.objects
        page = objects.get(number)
        require(page is not None and number >> 22 == 29, f"there is no menu page {number}")
        rows = []
        for (_, target), (_, label), (_, form) in zip(*(page.one(prop).rows for prop in (211, 210, 566))):
            oid, prop = int(target[1]), int(target[2])
            parts = dict(re.findall(r"\{([A-Z\d]{2})=([^{]*)", form[0].decode()))
            if hidden(parts.get("VR"), self.value):
                continue
            if parts["PT"] == "1" and oid >> 22 not in (29, 9):  # a schedule names its page in another way
                oid = int(parts.get("VO", oid))
            leads = oid if oid >> 22 == 29 and oid in objects else None
            rows.append(dict(label=label[0].decode(), value="" if parts["PT"] in ("16", "4") else self.shown_value(form[0].decode(), parts, oid, prop),
                             page=leads, heading=parts["PT"] == "16", edit=parts["PT"] == "3", level=int(parts.get("AL", 0))))
        return dict(number=number, title=page.scalar(28).decode(), rows=rows)

    def value(self, oid, prop=85):
        """A value of the trial, or the stored one when there is no trial."""
        if self.trial and (oid, prop) in self.trial.simulation.values:
            return self.trial.simulation.values[oid, prop]
        obj = self.compiled().device.objects.get(oid)
        if isinstance(obj, Record):
            return obj.stored_scalar if prop == 85 else None
        found = {p.number: p for p in obj.properties}.get(prop) if obj and oid >> 22 in OPEN else None
        return found.rows[0][1][0].decode() if found and len(found.rows) == 1 and len(found.rows[0][1]) == 1 else None

    def shown_value(self, form, parts, oid, prop):
        value = self.value(oid, 36 if prop == 662 else int(parts.get("PI", prop)))
        if value is None or parts["PT"] == "1" and "EN(" not in form:
            return ""
        names = re.search(r"\{EN\((.*?)\(\{", form)
        states = dict(reversed(item.rsplit("#", 1)) for item in names[1].split("$")) if names else {}
        if states:
            return states.get(str(int(float(value) != 0 if prop == 662 else float(value))), str(value))
        try:
            return f"{float(value):.{int(parts.get('DS', 0))}f} {MENU_UNITS.get(parts.get('UN'), '')}".strip()
        except ValueError:
            return str(value)

    # The trial

    def start(self, moment="2026-01-14T12:00:00", outdoor=None):
        """Start the application on simulated time. An outdoor temperature adds the simulated heat distribution centre."""
        self.trial = app.Trial(self.compiled(), datetime.fromisoformat(moment))
        self.plant, self.held = None, {}
        if outdoor is not None:
            require(fits(self.view), "the simulated plant needs the points of the three-circuit example")
            self.plant = Plant(self.trial, outdoor)
        return self.snapshot()

    def stop(self):
        self.trial = self.plant = None
        self.held = {}
        return None

    def running(self):
        require(self.trial, "start the simulation first")
        return self.trial

    def run(self, seconds, watch=()):
        """Run on and return the values at the end. The watched points also get up to 60 samples on the way."""
        trial, samples = self.running(), []
        require(0 < seconds <= 86400, "one step is at most a day")
        pieces = 1 if seconds < 2 else min(60, int(seconds))
        for piece in range(pieces):
            length = seconds / pieces if not self.plant else int(seconds * (piece + 1) // pieces) - int(seconds * piece // pieces)
            (self.plant or trial).run(length)
            samples.append([trial.simulation.clock.elapsed / 1000, *(trial.read(name) for name in watch if name in trial.names)])
        return self.snapshot() | dict(samples=samples)

    def put(self, name, value=None, fault=False, release=False):
        """Hold a sensor, a setting or a schedule at a value, make a sensor fail, or release it."""
        trial, section = self.running(), self.view.section.get(name)
        if release:
            self.held.pop(name, None)
        else:
            require(section == "sensors" or not fault, f"{name} is not a sensor")
            trial.write(name, trial.read(name) if fault else value, status=SENSOR_FAULT if fault else 0)
            self.held[name] = None if fault else value
        if self.plant and section == "sensors":
            self.plant.faults = {key: held for key, held in self.held.items() if self.view.section[key] == "sensors"}
            self.plant.report()
        elif release and section == "sensors":
            trial.write(name, trial.read(name))  # the fault goes away and the value stays
        elif release and section == "schedules":
            trial.write(name, None)
        elif release:
            trial.write(name, self.view.points[name]["value"])
        return self.snapshot()

    def process(self, outdoor=None, tap=None, broken=None, **pressures):
        """Change what surrounds the application: weather, hot water use, broken pumps and network pressures."""
        self.running()
        require(self.plant, "start the simulation with the plant first")
        if outdoor is not None:
            self.plant.outdoor = outdoor
        if tap is not None:
            self.plant.tap = tap
        if broken is not None:
            for name, exchanger in self.plant.exchangers.items():
                exchanger.pump_broken = name in broken
        require(pressures.keys() <= self.plant.pressure.keys(), "unknown part of the plant")
        self.plant.pressure |= pressures
        self.plant.report()
        return self.snapshot()

    def acknowledge(self, name):
        require(name in self.view.alarms, f"{name} is not an alarm")
        self.running().acknowledge(name)
        return self.snapshot()

    def snapshot(self):
        """All values of the trial by name. A value that is not a number becomes null."""
        trial = self.running()
        simulation, values = trial.simulation, {}
        for name, point in trial.names.items():
            value = simulation.values[point]
            values[name] = round(value, 4) if math.isfinite(value) else None
        alarms = [dict(name=name, text=data["text"], active=bool(values[name]), acknowledged=bool(simulation.read(trial.names[name][0], 0) & 0x80))
                  for name, (data, _, _) in self.view.alarms.items()]
        plant = self.plant and dict(outdoor=self.plant.outdoor, tap=self.plant.tap, primary=self.plant.hot,
                                    broken=[name for name, item in self.plant.exchangers.items() if item.pump_broken],
                                    rooms={name: round(item.room, 2) for name, item in self.plant.buildings.items()},
                                    valves={name: round(item.position, 1) for name, item in self.plant.exchangers.items()})
        return dict(time=simulation.clock.now.isoformat(timespec="seconds"), elapsed=simulation.clock.elapsed / 1000, values=values,
                    alarms=alarms, held=self.held, plant=plant)

    # Packages

    def compile(self, backup, output, libraries="", words="", language="en", unit=1):
        """Write the application for one controller into a new folder and check the result. Sends nothing."""
        self.compiled()
        files = model.read_files(backup)[0]
        own = base.kept_objects(files, model.read_files(words)[0] if words else None)
        application = app.compile_design(app.Design(self.data), language=language, own=own, unit=unit,
                                         libraries=model.read_files(libraries)[0] if libraries else files)
        app.save(application, output)
        return validate(output)

    @staticmethod
    def inspect(path):
        return inspect(path)

    @staticmethod
    def validate(path):
        return validate(path)

    @staticmethod
    def compare(left, right):
        return compare(left, right)


ACTIONS = ("catalog open mark_saved edit tidy undo state objects registers screen start stop run put process acknowledge "
           "compile inspect validate compare").split()
EDITS = ("add_block add_point set set_design set_group set_page connect rename rename_group rename_page remove duplicate move regroup "
         "add_group remove_group add_page remove_page").split()


def hidden(rule, value):
    """Whether the display hides a row. The rule is object|property|comparison|value, with 0 for equal and 5 for not equal."""
    if not rule:
        return False
    oid, prop, sign, wanted = rule.split("|")
    now = value(int(oid), int(prop))
    return now is not None and sign in ("0", "5") and (float(now) == float(wanted)) == (sign == "0")


def display_text(obj):
    """The text that the display shows for an object, if its class has one and it is not private."""
    if isinstance(obj, Record):
        return "" if obj.kind == model.SOFT else (obj.fields()["texts"] or [b""])[0].decode("utf-8", "replace")
    if obj.oid >> 22 not in OPEN | {0, 1, 3, 4}:
        return ""
    texts = obj.one(586).rows if any(p.number == 586 and p.rows for p in obj.properties) else ()
    return (texts[0][1][0] if texts else obj.scalar(28) or b"").decode("utf-8", "replace")


# Checks of finished folders


class Steps(list):
    """The results of a check, in the order in which they were made."""

    def add(self, title, state, detail=""):
        self.append(dict(title=title, state=state, detail=detail))

    def answer(self, **more):
        return dict(ok=all(step["state"] != "error" for step in self), steps=self, **more)


def fingerprint(files):
    """One checksum for all files of a folder: the SHA-256 of the sorted list of their checksums."""
    return digest("".join(f"{sha}  {path}\n" for path, sha in sorted(model.manifest(files).items())).encode())


def recorded(path):
    """The checksums that were written next to a folder: by the compiler or by the loader when it made a backup."""
    path = Path(path)
    build, plan = path.parent / "build.json", path.with_name(path.name + ".plan.json")
    if path.name == "Device" and build.is_file():
        return build.name, json.loads(build.read_text(encoding="utf-8"))["generated"]["hashes"]
    if plan.is_file():
        return plan.name, json.loads(plan.read_text(encoding="utf-8"))["backup"]["hashes"]
    return None, None


def read_parts(path, steps):
    """The files of a Device folder and their model, noting what is wrong."""
    files, _, ignored = model.read_files(path)
    steps.add("Files", "ok", f"{len(files)} files, {sum(map(len, files.values())):,} bytes")
    if ignored:
        steps.add("Other files", "warning", f"{len(ignored)} outside the parts of an application. They are left out")
    try:
        device = model.Device(files, libraries=False)
        device.audit()
        steps.add("Contents", "ok", f"Objects {len(device.objects)}, blocks {len(device.blocks)}, registers {len(device.mapping)}. "
                                    "Every part is the same when it is written again")
        return files, device
    except (ValueError, LookupError) as error:
        steps.add("Contents", "error", str(error))
        return files, None


def check_parts(files, device, steps):
    """What decides whether a controller can load the folder."""
    empty = device.empty_texts()
    steps.add("Display texts", "error" if empty else "ok",
              f"{len(empty)} values have an empty text, which can stop the control program" if empty else "No empty texts")
    kinds = Counter(block.get("filename") for block in device.blocks.values())
    missing, other = [], []
    for kind in sorted(kinds):
        name = kind.removeprefix(PREFIX)
        data = files.get(f"primitivetypes/{kind}.so")
        if data is None:
            missing.append(name)
        elif name not in CATALOG or digest(data) != CATALOG[name]["sha256"]:
            other.append(name)
    steps.add("Block libraries", "error" if missing else "warning" if other else "ok",
              "Missing: " + ", ".join(missing) if missing else "Not in the catalogue: " + ", ".join(other) if other
              else f"{len(kinds)} types, all of a known version")
    large = base.beyond(device)
    steps.add("Sizes", "warning" if large else "ok", "; ".join(large) or "Nothing is larger than in the original projects")
    physical = app.physical_pins(device)
    steps.add("Physical channels", "warning" if physical else "ok",
              f"{physical} connections between blocks and the I/O card" if physical else "No block uses the I/O card")


def inspect(path):
    """Check a Device folder, for example a backup. Values that can be private are not in the answer."""
    steps = Steps()
    files, device = read_parts(path, steps)
    name, hashes = recorded(path)
    if hashes is None:
        steps.add("Recorded checksums", "info", "There is no record next to the folder")
    else:
        same = hashes == model.manifest(files)
        steps.add("Recorded checksums", "ok" if same else "error", f"The files {'agree' if same else 'do not agree'} with {name}")
    summary = {}
    if device:
        check_parts(files, device, steps)
        count = starts(files)
        steps.add("Start counter", "info", f"{count} starts" if count is not None else "No starts recorded")
        try:
            base.kept_objects(files)
            draft = device.objects[base.DEVICE].name == model.DRAFT
            steps.add("Own settings", "warning" if draft else "ok",
                      "This is a draft without the settings of a controller" if draft else "A new application can be built on this folder")
        except ValueError as error:
            steps.add("Own settings", "warning", str(error))
        summary = dict(unit=device.unit, groups=[dict(name=group.get("name"), interval=int(group.get("execution_interval")), blocks=len(group))
                                                 for group in device.root.findall("application")])
    return steps.answer(fingerprint=fingerprint(files), **summary)


def validate(path):
    """Read a finished build back and check it: checksums, contents, the same result from the same design and the behaviour."""
    path, steps = Path(path), Steps()
    report = json.loads((path / "build.json").read_text(encoding="utf-8"))
    files, device = read_parts(path / "Device", steps)
    same = report["generated"]["hashes"] == model.manifest(files)
    steps.add("Recorded checksums", "ok" if same else "error", "The files are as they were written" if same else "The files have changed after the build")
    if device:
        check_parts(files, device, steps)
        libraries = files if any(name.startswith("primitivetypes/") for name in files) else None
        draft = device.objects[base.DEVICE].name == model.DRAFT
        again = None
        try:
            again = app.compile_design(report["design"], language=report["language"], own=None if draft else base.kept_objects(files),
                                       unit=device.unit, libraries=libraries)
            equal = again.files == files
            steps.add("Same result again", "ok" if equal else "error",
                      "The design gives the same files byte by byte" if equal else "The design gives other files")
        except ValueError as error:
            steps.add("Same result again", "error", str(error))
        if again and libraries:
            behaviour(files, steps)
        if draft:
            steps.add("Package", "info", "A draft cannot be sent to a controller")
        else:
            try:
                _, package = build_package(path / "Device")
                steps.add("Package", "ok", f"{package['files']} files, {package['bytes']:,} bytes, SHA-256 {package['sha256']}")
            except ValueError as error:
                steps.add("Package", "error", str(error))
    return steps.answer(fingerprint=fingerprint(files), path=str(path / "Device"))


def behaviour(files, steps, seconds=30):
    """Run the finished files with the libraries in them and with our own models, and compare every point."""
    pair = []
    for models in (False, True):
        simulation = Simulation(files, models=models)
        simulation.run(seconds)
        pair.append(simulation.values)
    differ = sum(value != pair[1][point] for point, value in pair[0].items())
    steps.add("Behaviour", "warning" if differ else "ok", f"{seconds} simulated seconds with the library files and with our own models: "
              + (f"{differ} of {len(pair[0])} points differ" if differ else f"all {len(pair[0])} points agree"))


def differences(one, other):
    """The fields that differ between two versions of an object. Values are shown only for classes without private data."""
    if isinstance(one, Record) and isinstance(other, Record):
        if one.kind == model.SOFT:
            a, b = (dict(value=o.stored_text if o.datatype == 10 else o.stored_scalar, name=o.name, flags=o.raw[140:146]) for o in (one, other))
        else:
            a, b = one.fields(), other.fields()
    elif isinstance(one, Record) or isinstance(other, Record):
        return ["another kind of object"]
    else:
        a, b = ({p.number: (p.tag, p.rows) for p in o.properties} for o in (one, other))
        names = {number: name for name, number in model.PROPERTIES.items()}
        a, b = ({names.get(number, f"property {number}"): value for number, value in o.items()} for o in (a, b))
    found = []
    for key in [*a, *(key for key in b if key not in a)]:
        if a.get(key) != b.get(key):
            simple = all(isinstance(o.get(key), (int, float)) for o in (a, b))
            found.append(f"{key} {a[key]:g} → {b[key]:g}" if simple and one.oid >> 22 in OPEN else key)
    return found or ["bytes without a known meaning"]


def compare(left, right):
    """What differs between two Device folders, for example a backup and a new build."""
    (one, device), (other, target) = (read_parts(path, Steps()) for path in (left, right))
    require(device and target, "one of the folders cannot be read. Check it first")
    a, b, wires = device.objects, target.objects, [Counter(), Counter()]

    def label(objects, oid):
        return dict(id=oid, kind=CLASS.get(oid >> 22, str(oid >> 22)), name=objects[oid].name.decode("utf-8", "replace"))

    for side, counter in zip((device, target), wires):
        for block, pin, _, oid, prop, _ in side.pins:
            counter[block, side.blocks[block].get("filename").removeprefix(PREFIX), pin, oid, prop] += 1
    blocks = [{(name, block.get("filename").removeprefix(PREFIX)) for name, block in side.blocks.items()} for side in (device, target)]
    common = blocks[0] & blocks[1]
    maps = model.compare_maps(device, target)
    return dict(
        files=dict(same=sum(other.get(path) == data for path, data in one.items()), added=sorted(other.keys() - one.keys()),
                   removed=sorted(one.keys() - other.keys()), changed=sorted(path for path in one.keys() & other.keys() if one[path] != other[path])),
        objects=dict(same=sum(oid in b and obj.encode() == b[oid].encode() for oid, obj in a.items()),
                     added=[label(b, oid) for oid in sorted(b.keys() - a.keys())], removed=[label(a, oid) for oid in sorted(a.keys() - b.keys())],
                     changed=[label(b, oid) | dict(fields=differences(a[oid], b[oid])) for oid in sorted(a.keys() & b.keys())
                              if a[oid].encode() != b[oid].encode()]),
        blocks=dict(same=len(common), added=sorted(f"{name} · {kind}" for name, kind in blocks[1] - common),
                    removed=sorted(f"{name} · {kind}" for name, kind in blocks[0] - common),
                    changed=sorted({f"{name}.{pin}" for name, kind, pin, _, _ in (wires[0] - wires[1]).keys() | (wires[1] - wires[0]).keys()
                                    if (name, kind) in common})),
        registers=dict(unit=[maps["unit_before"], maps["unit_after"]], same=len(device.mapping) - len(maps["removed"]),
                       added=len(maps["added"]), removed=len(maps["removed"])),
        fingerprints=[fingerprint(one), fingerprint(other)])


def main():
    bench = Workbench()
    for line in sys.stdin:
        try:
            reply = dict(result=bench.answer(json.loads(line, object_pairs_hook=app.unique_keys)))
        except Exception as error:  # the session with its unsaved design has to survive every request
            reply = dict(error=str(error) or type(error).__name__)
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
