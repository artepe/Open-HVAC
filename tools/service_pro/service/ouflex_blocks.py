"""The function blocks of the Ouflex: interfaces, wiring rules and simulation models of our own.

The interfaces are in ouflex_blocks.json. The models follow from observing the user's own library files and
are compared with them in the tests. They let an application run on any computer without those files. A few
large blocks have no exact model here. The local library files give their exact behaviour.
"""

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ouflex_arm import single
from ouflex_model import digest, require

CATALOG = json.loads(Path(__file__).with_name("ouflex_blocks.json").read_text(encoding="utf-8"))
PREFIX = "libOumanComponents."
UNCONNECTED = 15  # status byte of a pin without a source
MANUAL, BUS_FAULT, SENSOR_FAULT = 2, 4, 8  # bits of the status byte that SensorWatchAn separates
# The alarm blocks work together with an alarm object. These pins belong to its properties.
ALARM_PINS = dict(EvState=36, AckTrans=0, ActDelayWr=619, EscDelayWr=620, PriorityWr=538, GroupWr=613, AckWr=632)


@dataclass(frozen=True)
class Port:
    name: str
    direction: str  # input, output or internal
    type: str
    default: float
    optional: bool  # the block leaves out the input when nothing is connected to it
    written: bool  # an input whose value the block also changes


def ports(text, direction):
    for item in text.split():
        name, kind, marks, default = re.fullmatch(r"(\w+):(\w+?)([?!]*)(?:=(.+))?", item).groups()
        yield Port(name, direction, kind, float(default or 0), "?" in marks, "!" in marks)


# Internal variables are listed only for a block that an application makes store them in points.
PORTS = {name: {p.name: p for p in (*ports(entry["inputs"], "input"), *ports(entry["outputs"], "output"),
                                    *ports(entry.get("saved", ""), "internal"))}
         for name, entry in CATALOG.items()}


def library_path(name):
    return f"primitivetypes/{PREFIX}{name}.so"


def library(files, name):
    """The user's own library file for a block, when it is the version that the catalogue describes."""
    require(name in CATALOG, f"unknown function block {name}")
    data = files.get(library_path(name), b"")
    require(data, f"missing local library for {name}")
    require(digest(data) == CATALOG[name]["sha256"], f"another version of the library for {name}")
    return data


class Clock:
    """Simulated time, shared by all blocks of one application."""

    def __init__(self, start=datetime(2026, 1, 15, 12, 0)):
        self.start, self.elapsed = start, 0  # milliseconds

    @property
    def ticks(self):
        """The running count of milliseconds that the timers use."""
        return self.elapsed + 60_000 & 0xFFFFFFFF

    @property
    def now(self):
        return self.start + timedelta(milliseconds=self.elapsed)


class Model:
    """One block. Its pins and internal variables are attributes, like Input and Output."""

    def __init__(self, name, clock):
        require(name in MODELS, f"no simulation model for {name}")
        self.kind, self.clock = name, clock
        function, state = MODELS[name]
        self.function = function
        self.__dict__.update({p.name: p.default if p.type == "real" else int(p.default) for p in PORTS[name].values()})
        self.__dict__.update(state)
        self.status = {name: 0 for name in PORTS[name]}

    def used(self, name):
        return self.status[name] != UNCONNECTED

    def since(self, tick):
        return self.clock.ticks - tick & 0xFFFFFFFF

    def set(self, name, value, status=0):
        require(name in self.status, f"{self.kind} has no pin {name}")
        self.__dict__[name] = single(value) if PORTS[self.kind][name].type == "real" else int(value)
        self.status[name] = status

    def get(self, name):
        return self.__dict__[name]

    def place(self, name):
        """Where the value and the status of a pin are, as a container and a key for each."""
        return self.__dict__, name, self.status, name

    def step(self):
        self.function(self)


MODELS = {}


def model(name, **state):
    def add(function):
        MODELS[name] = function, state
        return function
    return add


def chain(operation):
    def run(b):
        total = b.A
        for i in range(1, 9):
            if b.used(f"B{i}"):
                total = single(operation(total, b.get(f"B{i}")))
        b.Output = total
    return run


def compare(operation):
    def run(b):
        b.Output = int(operation(b.A, b.B))
    return run


model("Add")(chain(lambda a, b: a + b))
model("Subtract")(chain(lambda a, b: a - b))
model("Multiply")(chain(lambda a, b: a * b))
model("GreaterThan")(compare(lambda a, b: a > b))
model("GreaterOrEqual")(compare(lambda a, b: a >= b))
model("LessThan")(compare(lambda a, b: a < b))
model("LessOrEqual")(compare(lambda a, b: a <= b))
model("Equal")(compare(lambda a, b: a == b))
model("Unequal")(compare(lambda a, b: a != b))


@model("Compare")
def _(b):
    b.GreaterThan, b.Equal, b.LessThan = int(b.A > b.B), int(b.A == b.B), int(b.A < b.B)


def connected(b, count=8):
    return [b.get(f"Input{i}") for i in range(1, count + 1) if b.used(f"Input{i}")]


@model("Average")
def _(b):
    total, values = 0.0, connected(b)
    for value in values:
        total = single(total + value)
    b.Output = single(total / len(values)) if values else math.nan


@model("And")
def _(b):
    b.Output = int(all(connected(b)))


@model("Or")
def _(b):
    b.Output = int(any(connected(b)))


@model("Nor")
def _(b):
    b.Output = int(not any(connected(b)))


@model("Not")
def _(b):
    b.Output = b.Input ^ 1


@model("Xor")
def _(b):
    b.Output = b.Input1 ^ b.Input2


@model("AnToBin")
def _(b):
    b.Output = int(b.Input != 0)


@model("SwitchAn")
@model("SwitchBin")
def _(b):
    b.Output = b.Input1 if b.Select else b.Input0


@model("MuxAn")
@model("MuxBin")
def _(b):
    number = int(b.Select)
    b.Output = b.get(f"Input{number if 0 <= number < 8 else 0}")


@model("DemuxBin_v2")
def _(b):
    for i in range(8):
        setattr(b, f"Output{i}", b.Input if int(b.Select) == i else b.Default)


@model("PrioritySelect_v2")
def _(b):
    if b.Enable != 1:
        b.Output, b.PriorityLvl = b.Default, 0.0
        return
    for i in range(1, 6):
        if b.used(f"Input{i}Enable") and b.get(f"Input{i}Enable") == 1:
            b.Output, b.PriorityLvl = b.get(f"Input{i}"), float(i)
            return
    b.Output, b.PriorityLvl = b.Default, single(b.ExtPriority + 5) if b.used("ExtPriority") else 6.0


@model("Limit")
def _(b):
    b.Output = b.Min if b.Input < b.Min else b.Max if b.Input > b.Max else b.Input
    b.MinLimitEffect = single(b.Min - b.Input) if b.Input < b.Min else 0.0
    b.MaxLimitEffect = single(b.Max - b.Input) if b.Input > b.Max and b.Input >= b.Min else 0.0


@model("Compensator")
def _(b):
    if b.In1 == b.In2:
        b.Output = b.Out1
        return
    slope = single(single(b.Out2 - b.Out1) / single(b.In2 - b.In1))
    value = single(b.Out1 + single(single(b.Input - b.In1) * slope))
    b.Output = min(max(value, min(b.Out1, b.Out2)), max(b.Out1, b.Out2))


@model("Curve_5p")
def _(b):
    b.In2, b.In4 = max(b.In2, -20.0), min(b.In4, 20.0)
    points = [(-20.0, b.Out1), (b.In2, b.Out2), (b.In3, b.Out3), (b.In4, b.Out4), (20.0, b.Out5)]
    (x1, y1), (x2, y2) = next((pair for pair in zip(points, points[1:]) if b.Input < pair[1][0]), points[3:])
    slope = single(single(y2 - y1) / single(x2 - x1)) if x1 != x2 else 0.0
    b.CurveOut = single(single(single(b.Input - x1) * slope) + y1)
    b.Output = b.Max if b.CurveOut > b.Max else b.Min if b.CurveOut < b.Min else b.CurveOut
    b.MaxLimitEffect = single(b.Max - b.CurveOut) if b.CurveOut > b.Max else 0.0
    b.MinLimitEffect = single(b.Min - b.CurveOut) if b.CurveOut < b.Min and b.CurveOut <= b.Max else 0.0


@model("Thermostat")
def _(b):
    if not b.Enable:
        b.Output = 0
        return
    reverse = bool(b.used("Reverse") and b.Reverse)
    above, below = b.Input >= single(b.Setpoint + b.Hysteresis), b.Input <= single(b.Setpoint - b.Hysteresis)
    if b.Mode == 1:
        if above or below:
            b.Output = int(not reverse if above else reverse)
    elif b.Mode == 2:
        b.Output = int(reverse if above or below else not reverse)
    elif reverse:
        b.Output = 1 if b.Input <= b.Setpoint else 0 if above else b.Output
    else:
        b.Output = 1 if b.Input >= b.Setpoint else 0 if below else b.Output


def left(b, delay, start):
    """Seconds that remain of a delay."""
    return single(single(single(delay * 1000) - b.since(start)) / 1000)


@model("OnOffDelay", last=0, start=0, active=0)
def _(b):
    enabled = (not b.used("Enable") or b.Enable) and (b.OnDelay != 0 or b.OffDelay != 0)
    on = off = 0.0
    if enabled:
        if bool(b.last) != bool(b.Input):
            b.active ^= 1
            if b.active:
                b.start = b.clock.ticks
        if b.active:
            on = left(b, b.OnDelay, b.start) if b.Input else 0.0
            off = 0.0 if b.Input else left(b, b.OffDelay, b.start)
            if on <= 0 and off <= 0:
                on, off, b.active = 0.0, 0.0, 0
    b.last, b.OnTimeLeft, b.OffTimeLeft = b.Input, on, off
    if on == 0 and off == 0:
        b.Output = b.Input


@model("StartDelay", start=0, active=0)
def _(b):
    if b.used("Reset") and b.Reset:
        b.Output, b.TimeLeft, b.active = 0, b.DelayTime, 0
        return
    if b.DelayTime == 0:
        b.Output, b.TimeLeft, b.active = 1, 0.0, 0
        return
    if not b.Output and not b.active:
        b.active, b.start = 1, b.clock.ticks
    if b.active:
        b.TimeLeft = left(b, b.DelayTime, b.start)
        if b.TimeLeft > 0:
            return
        b.active = 0
    b.Output, b.TimeLeft = 1, 0.0


@model("Pulse", last=0, on=0, off=0)
def _(b):
    value = b.Input if b.Enable else 0
    if not b.Enable and b.Mode:
        b.OnPulse = b.OffPulse = 0
    if b.last != value:
        if value:
            b.OnPulse, b.on = 1, b.clock.ticks
        else:
            b.OffPulse, b.off = 1, b.clock.ticks
        b.last = value
    length = single(b.PulseTime * 1000)
    if b.OffPulse == 1 and b.since(b.off) >= length:
        b.OffPulse = 0
    if b.OnPulse == 1 and b.since(b.on) >= length:
        b.OnPulse = 0


@model("Pwm", start=0)
def _(b):
    period = int(single(b.Interval * 1000)) & 0xFFFFFFFF
    if b.Input >= 100 or b.Input <= 0:
        b.Output, b.start = int(b.Input >= 100), b.clock.ticks - period & 0xFFFFFFFF
        return
    share = b.Input if b.Output == 1 else single(100 - b.Input)
    if b.since(b.start) >= int(single(single(share * period) / 100)):
        b.Output, b.start = int(b.Output != 1), b.clock.ticks


@model("CountUpDown", last=0, ready=0)
def _(b):
    low, high = b.used("Min"), b.used("Max")
    if not b.ready or b.used("Reset") and b.Reset:
        b.ready, b.Output = 1, b.InitialValue
    else:
        if not b.Enable:
            return
        if b.Input != b.last and (b.RisingEdge if b.Input == 1 else b.FallingEdge and b.Input == 0):
            b.Output = single(b.Output + (1 if b.Direction else -1))
        b.last = b.Input
        if low and high and b.Min > b.Max:
            b.Output = b.Min
            return
    if low and b.Output < b.Min:
        b.Output = b.Min
    elif high and b.Output > b.Max:
        b.Output = b.Max


@model("DateTime")
def _(b):
    t = b.clock.now
    b.Year, b.Month, b.Day, b.DayOfWeek = float(t.year), float(t.month), float(t.day), float(t.isoweekday())
    b.Hour, b.Min, b.Sec = float(t.hour), float(t.minute), float(t.second)


def moment(b, parts):
    """Sets the three outputs from the first part of the time that differs."""
    order = next(((now > wanted) - (now < wanted) for now, wanted in parts if now != wanted), 0)
    b.LessThan, b.Equal, b.GreaterThan = int(order < 0), int(order == 0), int(order > 0)


@model("DateTimeDetect")
def _(b):
    t = b.clock.now
    parts = dict(Year=t.year, Month=t.month, Day=t.day, Hour=t.hour, Min=t.minute, Sec=t.second)
    moment(b, [(now, b.get(name)) for name, now in parts.items() if b.used(name)])


@model("WeekDayDetect")
def _(b):
    moment(b, [(b.clock.now.isoweekday(), b.DayOfWeek)])


@model("SignalFilter", ready=0, kept=0.0, last=0)
def _(b):
    if not b.ready or not b.Enable:
        b.Output, b.kept, b.FilterEffect, b.last, b.ready = b.Input, b.Input, 0.0, b.clock.ticks, 1
        return
    passed, b.last = b.since(b.last), b.clock.ticks
    keep = single(math.exp(single(single(passed) / single(-1000 * abs(b.TimeConstant))))) if b.TimeConstant else 0.0
    b.kept = single(b.Input - single(single(b.Input - b.kept) * keep))
    b.Output = b.kept if b.TimeConstant >= 0 else single(single(b.Input + b.Input) - b.kept)
    b.FilterEffect = single(b.Output - b.Input)


@model("ValueChangeDetect", ready=0)
def _(b):
    if b.Reset:
        b.ChangeDetected = 0
    if not b.Enable:
        b.Output, b.ChangeDetected = b.Input, 0
        return
    if not b.ready:
        b.Output, b.ready = b.Input, 1
    change = abs(single(b.Output - b.Input))
    if change and change >= b.DeadBand:
        b.Output, b.ChangeDetected = b.Input, int(not b.Reset)


@model("SensorWatchAn")
def _(b):
    status = b.status["SensorInput"]
    b.Value, b.ManualControl = b.SensorInput, int(bool(status & MANUAL))
    b.BusFault, b.SensorFault = int(bool(status & BUS_FAULT)), int(bool(status & SENSOR_FAULT))
    b.ValueValid = int(not status & (BUS_FAULT | SENSOR_FAULT))


def bounded(value, low, high):
    return low if value < low else high if value > high else value


@model("HW_Pid", difference=0.0, change=0.0, last=0, start=1)
@model("Pid", difference=0.0, change=0.0, last=0, start=1)
def _(b):
    low, high = (b.Min, b.Min) if b.Min > b.Max else (b.Min, b.Max)
    if not b.Enable:
        b.Output, b.Diff, b.Change, b.start = low, 0.0, 0.0, 1
        return
    passed, now = b.since(b.last), b.clock.ticks
    if passed < single(b.CtrlSpace * 1000):
        b.Change = 0.0
        return
    b.last = now
    if b.used("Hold") and b.Hold:
        b.Change = 0.0
        return
    b.Diff = error = single(b.Measure - b.SetPoint)
    moved = single(error - b.difference)
    follow = not b.start and b.used("Feedback")
    base = bounded(b.Balance if b.start else b.Output, low, high)
    b.start = 0
    if b.DeadBand != 0 and -b.DeadBand <= error <= b.DeadBand:
        b.Output, b.Change, b.difference, b.change = base, 0.0, error, moved
        return
    gain, seconds, total = single(100 / b.P) if b.P else math.inf, single(passed / 1000), 0.0
    if b.P:
        total = single(gain * moved)
    if b.I:
        total = single(total + single(single(single(gain * error) / b.I) * seconds))
    if b.D:
        total = single(total + single(single(single(single(moved - b.change) * gain) / seconds) * b.D))
    b.difference, b.change = error, moved
    total = bounded(-total if b.Reverse else total, -100.0, 100.0)
    if follow and (b.Output > b.Feedback and -b.BreakBand > total or b.Output < b.Feedback and b.BreakBand < total):
        base = b.Feedback
    b.Output, b.Change = bounded(single(base + total), low, high), total


ACTUATOR = dict(ready=0, last=0, wanted=0.0, low=0.0, high=0.0, direction=0, local=0.0, before=0.0,
                calibration=0, begun=0, forced=0, manual=0)


def target(b, follow):
    """The common part of the motor drivers: calibration, play of the actuator and dead band."""
    aim, calibrates = bounded(b.Input, 0.0, 100.0), b.used("CalibEn")
    if not b.ready:
        b.ready, b.last, b.low, b.high = 1, b.clock.ticks - 100, aim, aim
        if calibrates and b.CalibEn == 1:
            b.calibration = 1
    if calibrates and b.CalibEn and b.used("ForceCalib") and b.ForceCalib > b.forced and not b.calibration:
        b.calibration = 1
    b.forced = b.ForceCalib
    if b.used("ManualOn") and b.ManualOn == 1:
        b.calibration, b.manual = 0, 1
    elif b.manual:
        b.calibration, b.manual = 1, 0
    if b.used("BreakBand"):
        follow(b, aim, turned(b, aim))
    else:
        b.local = b.before = aim
    dead = b.DeadBand if b.used("DeadBand") else 0.0
    if not b.calibration and (b.local > single(b.wanted + dead) or b.local < single(b.wanted - dead)):
        b.wanted = b.local
    if b.calibration == 1:
        b.begun, b.calibration = b.clock.ticks, 2
    if b.calibration == 2:
        b.wanted = 0.0
        if b.since(b.begun) > single(b.CloseTime * 1100) or not b.CalibEn:
            b.calibration, b.local, b.before, b.low, b.high = 0, aim, aim, aim, aim


def turned(b, aim):
    """Take up the play when the direction changes. Also true while the input is still inside the play."""
    band, turn = b.BreakBand, False
    if b.high < aim:
        b.high, b.direction = aim, 1
    if b.low > aim:
        b.low, b.direction = aim, -1
    if b.direction == 1 and single(b.high - band) > aim:
        b.direction, b.low, turn = -1, aim, True
    if b.direction == -1 and single(b.low + band) < aim:
        b.direction, b.high, turn = 1, aim, True
    if turn:
        b.local = single(b.Output + single(aim - b.low)) if b.direction == 1 else single(b.Output - single(b.high - aim))
        b.before = aim
    return turn or (b.direction == 1 and single(b.high - band) <= aim < b.high
                    or b.direction == -1 and b.low < aim <= single(b.low + band))


def follow_input(b, aim, inside):
    if not inside:
        b.local = b.before = aim


@model("MotorDriverV", average=100, **ACTUATOR)
def _(b):
    target(b, follow_input)
    # The step follows the average time between runs, which changes by a fifth of the difference.
    difference = b.since(b.last) - b.average
    b.average = min(max(b.average + int(difference / 5), 10), 5000)
    b.last = b.clock.ticks
    if b.wanted > b.Output:
        step = single(b.average * 100 / single(b.OpenTime * 1000)) if b.OpenTime else math.inf
        b.Output = b.wanted if single(b.wanted - b.Output) < step else single(b.Output + step)
    elif b.wanted < b.Output:
        step = single(b.average * 100 / single(b.CloseTime * 1000)) if b.CloseTime else math.inf
        b.Output = b.wanted if single(b.Output - b.wanted) < step else single(b.Output - step)
    b.Output = bounded(b.Output, 0.0, 100.0)


def follow_change(b, aim, inside):
    """Moves by the change of the input. Near an end the actuator gets a full drive to that end once."""
    if not inside:
        b.local, b.before = single(b.local + single(aim - b.before)), aim
    if aim < 0.5 or aim > 99.5:
        b.local = b.before = aim
        side = -1 if aim < 0.5 else 1
        setattr(b, "low" if side < 0 else "high", aim)
        if not b.edge:
            b.edge, b.edge_start = side, b.clock.ticks


def move(b, passed, duration, sign):
    """The position after a drive in one direction. Stops at the wanted position."""
    length = int(single(duration * 1000))
    step = single(single(single(passed) * 100) / length) if length else math.inf
    if (b.position - b.wanted) * sign > 0:
        b.moving = 0
    elif (single(b.position + sign * step) - b.wanted) * sign > 0:
        b.position, b.moving = b.wanted, 0
        if b.position > 100 if sign > 0 else b.position < 0:
            b.position = b.wanted = b.local = b.Output
    else:
        b.position = single(b.position + sign * step)


@model("MotorDriver3p", position=0.0, moving=0, edge=0, edge_start=0, **ACTUATOR)
def _(b):
    target(b, follow_change)
    passed = b.since(b.last)
    for sign, duration in ((1, b.OpenTime), (-1, b.CloseTime)):
        if b.moving == sign:
            move(b, passed, duration, sign)
        elif not b.moving and (b.wanted - b.position) * sign > 0:
            b.moving = sign
    if b.moving:
        b.edge = 0
    if b.edge and b.since(b.edge_start) < single((b.OpenTime if b.edge > 0 else b.CloseTime) * 1100):
        b.Drive = float(b.edge)
    else:
        b.Drive = -1.0 if b.calibration == 2 else float(b.moving)
    b.Output, b.last = bounded(b.position, 0.0, 100.0), b.clock.ticks


@model("DataStorageAn")
def _(b):
    place = int(b.Location) & 0xFFFF
    b.Output = 0.0
    if place < 61:
        name = f"m_Buf{place}"
        if b.WriteEnable and abs(int(single(b.Input - b.get(name)))) >= b.ChangeToSave:  # whole units only
            setattr(b, name, b.Input)
        b.Output = b.get(name)
    for i in range(61):
        setattr(b, f"Loc{i}", b.get(f"m_Buf{i}"))


def alarm(active):
    """The common part of the alarm blocks. The alarm object waits for the delays and keeps the event state."""
    def run(b):
        b.EntryDelay, b.ExitDelay = max(b.EntryDelay, 0.0), max(b.ExitDelay, 0.0)
        if not b.ready:
            b.IsInactive, b.IsActive, b.IsAcked, b.ready = 1, 0, 1, 1
            b.ActDelayWr, b.EscDelayWr, b.PriorityWr, b.GroupWr = 5, 5, 1, 1
            b.enabled, b.button = b.Enable, b.AckAlarm
        for name, target in (("EntryDelay", "ActDelayWr"), ("ExitDelay", "EscDelayWr")):
            if b.used(name):
                setattr(b, target, int(b.get(name)) & 0xFFFF)
        if b.used("Group") and 1 <= b.Group <= 10:
            b.GroupWr = int(b.Group)
        if b.used("Priority") and 1 <= b.Priority <= 5:
            b.PriorityWr = int(b.Priority)
        b.AlarmCondition = int(bool(b.Enable) and active(b))
        event = int(b.EvState != 0)
        if b.IsInactive == event:
            b.IsInactive = 1 - event
            if event:
                b.IsAcked = 0
        b.IsActive = 1 - b.IsInactive
        if b.IsInactive or b.AckTrans >> 7 == 1:
            b.IsAcked = 1
        if b.AckOnDisable != 0 and b.enabled and not b.Enable and not b.IsInactive or not b.button and b.AckAlarm:
            b.AckWr = 1
        b.enabled, b.button = b.Enable, b.AckAlarm
    return run


@model("AnalogAlarm", ready=0, enabled=0, button=0)
@alarm
def _(b):
    b.Hysteresis = max(b.Hysteresis, 0.0)
    low, high = b.used("LowLimit"), b.used("HighLimit")
    if low and high and b.HighLimit < b.LowLimit:
        b.HighLimit = b.LowLimit
    if b.AlarmCondition:
        return (low and b.Input < single(b.LowLimit + b.Hysteresis)
                or high and b.Input > single(b.HighLimit - b.Hysteresis))
    return low and b.Input < b.LowLimit or high and b.Input > b.HighLimit


@model("DeviationAlarm", ready=0, enabled=0, button=0)
@alarm
def _(b):
    b.Hysteresis, b.MaxDeviation = max(b.Hysteresis, 0.0), max(b.MaxDeviation, 0.0)
    difference = abs(single(b.SetPoint - b.Measurement))
    return difference >= (single(b.MaxDeviation - b.Hysteresis) if b.AlarmCondition else b.MaxDeviation)


@model("ContradictionAlarm", ready=0, enabled=0, button=0)
@alarm
def _(b):
    return b.Indication != b.Control


APPROXIMATE = {"HW_Pid"}  # the plain controller stands for it: without the automatic band, boost and anticipation
