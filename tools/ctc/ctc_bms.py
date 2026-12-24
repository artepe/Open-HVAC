"""Read a CTC heat pump over Modbus TCP, and change a few of its settings (experimental).

ctc_bms.csv has the registers of CTC's document 16260016-3 (2026-02-02) with names of our own.
Each display tells which of them it uses.
"""
from __future__ import annotations

import csv
import time
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .modbus import ModbusError

FIRST = 61500  # The limits and the bits for use are in the order of the registers from here
BLOCK = 100  # The most registers that the display sends at a time
COUNT, ALARM_LIST, INFO_LIST = 65133, range(65010, 65060), range(65060, 65070)
ERRORS = (OSError, ModbusError)

STATES = {
    "level": {0: "Economy", 1: "Normal", 2: "Comfort", 3: "Custom"},
    "allowed": {0: "Blocked", 1: "Allowed"},
    "mode": {0: "Auto", 1: "On", 2: "Off"},
    "on": {0: "Off", 1: "On"},
    "valve": {0: "Close", 1: "Inactive", 2: "Open"},
    "system": dict(enumerate((
        "Heat pump, upper tank", "Heat pump, lower tank", "Additional heat",
        "Heat pump and additional heat", "Heating", "Hot water", "Pool", "Off", "Heating mix",
        "Wood", "Hot water and heating", "Cooling", "Swap"))),
    "heat_pump": {
        0: "Off, start delay", 1: "Off, ready to start", 2: "Waiting for flow", 3: "Heating",
        4: "Defrosting", 5: "Cooling", 6: "Off, blocked", 7: "Off, alarm", 8: "Function test",
        30: "Not defined", 31: "Compressor not enabled", 32: "Communication error",
        33: "Charging hot water"},
    "heating_system": {0: "Heating off", 1: "Vacation", 2: "Night reduction", 3: "On"},
    "smart_grid": {0: "Normal", 1: "Blocked", 2: "Low price", 3: "High capacity"},
    "periodic": {0: "Not defined", 1: "Active", 2: "Off", 3: "Off, the last one failed"},
}

# The settings that can be changed. Most ranges are from CTC's manuals. The ones for the room
# temperature and the night reductions are our own. The pump has its own limits as well.
LIMITS = {
    "hot_water_mode": (0, 2), "hot_water_outlet": (38, 65), "extra_hot_water": (0, 10),
    "vacation_days": (0, 300),
    **{f"hs{n}_{setting}": limits for n in range(1, 5) for setting, limits in {
        "program": (0, 3), "room_setting": (10, 30), "inclination": (25, 85),
        "adjustment": (-20, 20), "heating_off": (2, 30),
        "night_room": (-10, 0), "night_flow": (-20, 0)}.items()},
}

# Codes in CTC's manuals for the EcoZenith i250 and i360, EcoPart i600M and EcoLogic S
ALARMS = {
    1: "Frost risk", 2: "External boiler sensor", 3: "Brine in sensor", 5: "Brine out sensor",
    7: "Buffer tank sensor", 10: "Compressor type missing", 12: "Hot water tank sensor",
    13: "Expansion valve control", 15: "External boiler out sensor", 16: "Solar in sensor",
    17: "Solar out sensor", 18: "External hot water tank sensor", 19: "Pool sensor",
    21: "Motor protection communication", 24: "Fuse tripped", 26: "Heat pump",
    27: "Heat pump communication", 28: "Heat pump in sensor", 29: "Heat pump out sensor",
    30: "Outdoor sensor", **{30 + n: f"Flow sensor {n}" for n in range(1, 5)},
    35: "High pressure switch", 36: "High pressure sensor", 37: "Discharge gas sensor",
    40: "Low brine flow", 41: "Low brine temperature", 43: "Low pressure sensor",
    44: "High compressor temperature", 45: "Low evaporation", 46: "High evaporation",
    47: "Low suction gas temperature", 48: "Low evaporation, expansion valve",
    49: "High evaporation, expansion valve", 50: "Low superheat, expansion valve",
    **{51 + n: f"Phase {n} missing" for n in range(1, 4)}, 55: "Wrong phase order",
    56: "Motor protection communication", 57: "Motor protection, high current",
    58: "Motor protection, low current", 61: "Maximum thermostat",
    63: "Relay card communication", **{73 + n: f"Room sensor {n}" for n in range(1, 5)},
    80: "Suction gas sensor", 86: "Expansion card communication",
    **dict.fromkeys(range(87, 110), "Compressor driver"), 117: "Compressor driver offline",
    123: "Low room temperature, heating system 1", 135: "Frost risk",
    137: "Differential thermostat sensor", 138: "EcoTank lower sensor",
    139: "EcoTank upper sensor", 140: "External heat source tank sensor", 152: "Four-way valve",
    155: "SmartControl", 158: "Ventilation filter", 160: "Suction gas sensor",
    163: "Defrosting took too long", 211: "Frost risk, low flow",
    216: "Flow temperature difference", 217: "Charge pump flow",
    218: "Frost risk, repeated", 219: "Frost risk, low flow, repeated",
    220: "Flow temperature difference, repeated", 221: "Charge pump flow, repeated",
}
INFOS = {
    2: "Heating system 1 off", 3: "Cooling active", 5: "Heating system 2 off",
    6: "Heating system 3 off", 7: "Heating system 4 off", 8: "Heat pump off by tariff",
    9: "Compressor blocked", 10: "Immersion heater off by tariff", 11: "Ripple control",
    12: "Electric heating reduced, high current", 13: "Start delay", 14: "Floor function",
    17: "SmartGrid, blocked", 18: "SmartGrid, high capacity", 19: "SmartGrid, low price",
    **{20 + n: f"Heating system {n} by remote control" for n in range(1, 5)},
    28: "Vacation", 29: "Hot water venting", 30: "Driver blocked, low voltage",
    31: "Driver blocked, alarm", 50: "Power limited",
}


class Refused(ValueError):
    """A check stopped the change before anything was sent."""


class Register(NamedTuple):
    number: int
    key: str
    name: str
    unit: str
    divisor: int
    kind: str  # s16, u16 or u32
    states: str  # A name in STATES, when the numbers are codes
    home: bool  # Shown in Home Assistant
    products: tuple[str, ...]

    @property
    def addresses(self):
        """The register, and for a 32-bit counter also the one with its upper half."""
        if self.kind != "u32":
            return (self.number,)
        return self.number, 62329 if self.number == 62191 else self.number + 1

    @property
    def use(self):
        """Where the display tells if it uses this register: address and bit."""
        word, bit = divmod(self.number - FIRST, 16)
        return 62500 + word, bit

    @property
    def limits(self):
        """Addresses of the pump's own maximum, minimum and step. Only settings have them."""
        first = 60000 + 3 * (self.number - FIRST)
        return (first, first + 1, first + 2) if self.number < 62000 else ()

    def value(self, raw):
        """Turn the pump's own number into degrees, hours or text."""
        if raw is None:
            return None
        if self.states:
            return STATES[self.states].get(raw, f"Unknown ({raw})")
        return raw / self.divisor if self.divisor > 1 else raw

    def shown(self, raw):
        return "not available" if raw is None else f"{self.value(raw)} {self.unit}".strip()


class Span(NamedTuple):
    """What a setting can be set to."""
    minimum: float
    maximum: float
    step: float


class Result(NamedTuple):
    """A change in the pump's own numbers. `after` is None if it could not be read."""
    register: Register
    before: int
    sent: int
    after: int | None
    answer: str


@lru_cache(maxsize=None)
def registers():
    """The register list by key."""
    with open(Path(__file__).with_suffix(".csv"), encoding="utf-8", newline="") as file:
        rows = [Register(int(row.pop("register")), row.pop("key"), row.pop("name"),
                         row.pop("unit"), round(1 / float(row.pop("factor"))), row.pop("kind"),
                         row.pop("states"), row.pop("home") == "x",
                         tuple(product for product, mark in row.items() if mark == "x"))
                for row in csv.DictReader(file)]
    return {register.key: register for register in rows}


@lru_cache(maxsize=None)
def documented():
    """Every address in CTC's list. Others are never read, not even between two of these."""
    return frozenset((COUNT, *ALARM_LIST, *INFO_LIST)).union(
        *((*register.addresses, *register.limits, register.use[0])
          for register in registers().values()))


def blocks(addresses):
    """Join addresses into requests. Yield the first address and the number of them."""
    known, first, last = documented(), None, None
    for address in sorted(addresses):
        if first is not None and (address - first >= BLOCK
                                  or not known.issuperset(range(last, address))):
            yield first, last - first + 1
            first = None
        if first is None:
            first = address
        last = address
    if first is not None:
        yield first, last - first + 1


def read(client, addresses):
    """Read addresses. The ones that this display does not have are left out."""
    words = {}
    waiting = list(blocks(addresses))
    while waiting:
        first, count = waiting.pop(0)
        try:
            words.update(enumerate(client.read(first, count), first))
        except ModbusError as error:
            if error.exception_code not in (2, 3):
                raise
            if count > 1:  # An older display may lack the end of the list
                half = count // 2
                waiting[:0] = (first, half), (first + half, count - half)
    return words


def in_use(client):
    """The registers that this installation uses."""
    words = read(client, {register.use[0] for register in registers().values()})
    return [register for register in registers().values()
            if words.get(register.use[0], 0) >> register.use[1] & 1]


def decode(register, words):
    """The pump's own number for a register, or None if it is missing or cannot be right."""
    parts = [words.get(address) for address in register.addresses]
    if None in parts:
        return None
    raw = parts[0] + (parts[1] << 16) if register.kind == "u32" else parts[0]
    if register.kind == "s16" and raw > 32767:
        raw -= 65536
    if register.unit == "°C" and not -60 <= raw / register.divisor <= 500:
        return None
    return raw


def alarms(client):
    """Two lists, the active alarms and the information texts, or None if the display has neither."""
    count = read(client, [COUNT]).get(COUNT)  # The display fills the lists when this is read
    if count is None:
        return None
    found = []
    for active, place, letter, names in ((count & 255, ALARM_LIST, "E", ALARMS),
                                         (count >> 8, INFO_LIST, "I", INFOS)):
        words = read(client, place[:2 * active])
        found.append([f"{letter}{words[code]:03} {names.get(words[code], '')}".strip()
                      + (" (heat pump)" if words[pump] else "")
                      for pump, code in zip(place[::2], place[1::2]) if code in words])
    return found


def span(register, words):
    """What a setting can be set to now in the pump's own numbers, or None.

    Both our limits and the pump's apply.
    """
    pump = [words.get(address) for address in register.limits]
    if register.key not in LIMITS or None in pump:
        return None
    highest, lowest, step = (word - 65536 if word > 32767 else word for word in pump)
    low, high = (limit * register.divisor for limit in LIMITS[register.key])
    low, high, step = max(low, lowest), min(high, highest), max(step, 1)
    low += (lowest - low) % step  # The pump counts its steps from its own minimum
    high -= (high - lowest) % step
    return Span(low, high, step) if low <= high else None


def options(register, allowed):
    """The texts that a setting with codes can be set to."""
    return tuple(text for code, text in STATES[register.states].items()
                 if allowed.minimum <= code <= allowed.maximum)


def choices(register, allowed):
    """What a setting can be set to, as a text."""
    if register.states:
        return ", ".join(options(register, allowed))
    return (f"{register.value(allowed.minimum)} – {register.shown(allowed.maximum)}"
            f" in steps of {register.value(allowed.step)}")


def encode(register, value):
    """Turn a typed value such as 21.5 or comfort into the pump's own number."""
    text = str(value).strip()
    if register.states:
        for code, name in STATES[register.states].items():
            if text.casefold() == name.casefold():
                return code
        raise ValueError(f"{register.name} cannot be {text}.")
    try:
        number = Decimal(text.replace(",", ".")) * register.divisor
    except InvalidOperation:
        number = Decimal("NaN")
    if not number.is_finite():
        raise ValueError(f"{text} is not a number.")
    if number != number.to_integral_value():
        raise ValueError(f"{text} has too many decimals.")
    return int(number)


def check(client, register, value, expected):
    """Make every check. Return the present and the new value in the pump's own numbers."""
    if register.key not in LIMITS:
        raise ValueError(f"{register.name} cannot be changed.")
    target, known = encode(register, value), encode(register, expected)
    try:
        words = read(client, (register.number, register.use[0], *register.limits))
    except ERRORS as error:
        raise ValueError(f"The pump could not be read: {error}.") from None
    before = decode(register, words)
    if before is None or not words.get(register.use[0], 0) >> register.use[1] & 1:
        raise ValueError(f"{register.name} is not in use in this pump.")
    if before != known:
        raise ValueError(f"The pump has {register.shown(before)}, not {register.shown(known)}.")
    allowed = span(register, words)
    if allowed is None:
        raise ValueError(f"The pump gives no usable limits for {register.name}.")
    if target != before and target not in range(allowed.minimum, allowed.maximum + 1, allowed.step):
        raise ValueError(f"{register.name} can be set to: {choices(register, allowed)}.")
    return before, target


def change(client, key, value, expected, sending):
    """Change one setting. The change is sent once and never repeated.

    `sending` is called with the register and the present and new value after every check, just
    before the change is sent. An error from it stops the change.
    """
    register = registers()[key]
    try:
        before, target = check(client, register, value, expected)
    except ValueError as error:
        raise Refused(f"{error} Nothing was written.") from None
    if target == before:
        return Result(register, before, target, before, "nothing to change")
    sending(register, before, target)
    try:
        client.write(register.number, [target & 0xFFFF])
        answer = "accepted"
    except ERRORS as error:  # A missing answer does not mean that the change failed
        code = getattr(error, "exception_code", None)
        answer = f"refused, exception {code}" if code else f"no answer, {error}"
    after = None
    for _ in range(3):
        time.sleep(1)
        try:
            after = decode(register, read(client, register.addresses))
        except ERRORS:
            continue
        if after == target:
            break
    return Result(register, before, target, after, answer)
