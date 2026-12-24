"""Experimental: change one setting of the pump. The recorder does not use this module.

A change is sent once (FC06) and never repeated. Its result comes from reading the setting back.
"""
import json
import os
import struct
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from .modbus import ModbusError, exchange
from .points import Point

GENESIS = 12  # Nobody has written to a real pump yet, and only this version has been read from one
STEP = 500  # Largest change at a time, in hundredths of a degree
HYSTERESIS = 500  # Smallest gap between the start and stop of hot water


class Setting(NamedTuple):
    address: int
    low: int
    high: int


CURVE = [f"curve_{i}" for i in range(1, 8)]  # 1 is the warmest outdoor temperature
# Thermia's manual gives no limits for these settings. The ranges (°C) are this project's own.
SETTINGS = {
    "comfort_wheel": Setting(5, 15, 25),
    **{name: Setting(6 + i, 10, 65) for i, name in enumerate(CURVE)},
    "heating_stop": Setting(16, 10, 25),
    "hot_water_start": Setting(22, 40, 55),
    "hot_water_stop": Setting(23, 45, 60),
}


def hundredths(text):
    """Turn a typed value such as 21.5 into the number that the pump stores."""
    try:
        value = Decimal(str(text).replace(",", ".")) * 100
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite():
        raise ValueError(f"{text} is not a number.")
    if value != value.to_integral_value():
        raise ValueError(f"{text} has more than two decimals.")
    return int(value)


def degrees(value):
    return f"{value / 100:.2f}".rstrip("0").rstrip(".") + " °C"


def span(least, most):
    return f"{degrees(least)} – {degrees(most)}" if least <= most else "nothing"


def fetch(reader, fc, address):
    """Read one value as the pump stores it, or raise an error."""
    sample = reader.ask(Point(fc, address, "", "s16"))
    if sample["value"] is None:
        raise ConnectionError(f"FC{fc:02d}/{address} could not be read: {sample['status']}.")
    return int(sample["value"])


def present(reader):
    """The settings and the pump's own limits for the curve (3 and 4), by address."""
    return {address: fetch(reader, 3, address)
            for address in (3, 4, *(setting.address for setting in SETTINGS.values()))}


def allowed(name, now):
    """The range for a new value: ours, narrowed by what the pump has now."""
    address, low, high = SETTINGS[name]
    least = [low * 100, now[address] - STEP]
    most = [high * 100, now[address] + STEP]
    if name in CURVE:  # Within the pump's own limits and between the points next to it
        least.append(now[4])
        most.append(now[3])
        if name != CURVE[0]:
            least.append(now[address - 1])
        if name != CURVE[-1]:
            most.append(now[address + 1])
    elif name == "hot_water_start":
        most.append(now[23] - HYSTERESIS)
    elif name == "hot_water_stop":
        least.append(now[22] + HYSTERESIS)
    return max(least), min(most)


def prepare(reader, name, value, expected):
    """Make every check and return the present value. Nothing is sent before this has passed."""
    if fetch(reader, 4, 57) != GENESIS:
        raise ValueError(f"Settings can be changed only on Genesis {GENESIS} so far.")
    least, most = allowed(name, present(reader))
    if not least <= value <= most:
        raise ValueError(f"{name} can be set to {span(least, most)} at the moment.")
    before = fetch(reader, 3, SETTINGS[name].address)
    if before != expected:
        raise ValueError(f"The pump has {degrees(before)}, not {degrees(expected)}.")
    return before


def note(journal, **row):
    """Add a line to the journal and make sure that it is on the disk."""
    with open(journal, "a", encoding="utf-8") as file:
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        file.write(json.dumps({"time": stamp, **row}, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())


def send(reader, address, value):
    """Send the change once and describe the answer. A missing answer does not mean that it failed."""
    reader.wait()
    reader.transaction = (reader.transaction + 1) % 65536
    request = struct.pack(">BHH", 6, address, value)
    try:
        if exchange(reader.sock, reader.unit, reader.transaction, request) != request:
            raise ConnectionError("unexpected answer")
        return "accepted"
    except ModbusError as error:
        return f"refused, {error}"
    except OSError as error:
        reader.close()
        return f"no answer, {error}"


def change(reader, name, value, expected, journal, log=print):
    """Change one setting. Return True when the pump confirms the new value."""
    try:
        value = hundredths(value)
        before = prepare(reader, name, value, hundredths(expected))
    except (ValueError, ConnectionError) as error:
        raise ValueError(f"{error} Nothing was written.") from None
    if value == before:
        log(f"{name} is already {degrees(before)}. Nothing was written.")
        return True

    address = SETTINGS[name].address
    row = {"setting": name, "address": f"FC03/{address}",
           "before": before / 100, "value": value / 100}
    note(journal, **row, result="sending")
    answer, after = "interrupted", None
    try:
        answer = send(reader, address, value)
        for _ in range(3):
            time.sleep(1)
            try:
                after = fetch(reader, 3, address)
            except ConnectionError:
                continue
            if after == value:
                break
    except KeyboardInterrupt:
        pass  # The change may have been sent, so its result still belongs in the journal

    if after is None:
        result = "unknown"
        log(f"The change was sent, but its result is not known ({answer}). "
            f"Check {name} on the pump's display.")
    elif after == value:
        result = "confirmed"
        log(f"{name} is now {degrees(after)} (was {degrees(before)}). "
            "Check it on the pump's display.")
    else:
        result = "not confirmed"
        log(f"{name} was not confirmed ({answer}). The pump has {degrees(after)}.")
    note(journal, **row, result=result, answer=answer, after=None if after is None else after / 100)
    return after == value
