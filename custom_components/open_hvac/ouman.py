"""Blocking controller operations. Each poll owns and closes its transport."""
from __future__ import annotations

import json
import math
import os

from . import usb_identity
from .drivers import airfi, c203_rtu, c203_usb, modbus, ouman_203, pointmap, s203_usb
from .drivers.ouman import PROPS as EH800_SETTINGS, OumanUSB, signed
from .drivers.eh800_names import NAMES as EH800_NAMES
from .drivers.ouman_native import eh203
from .drivers.ouman_native.profile import EH201V
from .drivers.ouman_native.serial_client import Client as SerialClient
from .drivers.session import Session
from .profiles import (CONTROLLABLE, GT_PROFILE, OUFLEX_MODELS, SERIAL_SETTINGS, Point, Setting, TCP_MODELS,
                       ouflex_map, registers)

MAX_SILENT = 3  # Readings in a row without any reply. Each costs a full timeout.
GATEWAY_ERRORS = (10, 11)  # Modbus exceptions of a gateway that cannot reach the controller
NO_REGISTER = "The controller has no such register"


class MapMismatch(ValueError):
    """The point map is for another application than the one that runs on the controller."""


class OuflexIdentityError(ValueError):
    """No matching vendor and product code from the configured Ouflex A."""


# C203 application 1.5.4 and S203 16M 3.0.10, property 85. The C203
# document addresses below are one-based. Its temperatures occupy two words.
# key, label, C203 object, S203 object, C203 register, decimals, circuit
CONSOLE = (
    ("outdoor", "Outdoor temperature", 20, 21, 201, 1, None),
    ("h1_supply", "H1 supply", 21, 22, 203, 1, "h1"),
    ("h1_return", "H1 return", 22, 23, 205, 1, "h1"),
    ("h2_supply", "H2 supply", 24, 25, 209, 1, "h2"),
    ("h2_return", "H2 return", 25, 26, 211, 1, "h2"),
    ("dhw_supply", "Hot water supply", 27, 28, 215, 1, "dhw"),
    ("dhw_return", "Hot water circulation", 28, 29, 217, 1, "dhw"),
    ("h1", "H1 in use", 245, 273, 262, 0, None),
    ("h2", "H2 in use", 246, 274, 278, 0, None),
    ("dhw", "Hot water in use", 247, 275, 541, 0, None),
    ("h1_target", "H1 calculated supply", 100, 135, 419, 1, "h1"),
    ("h2_target", "H2 calculated supply", 60, 173, 272, 1, "h2"),
    ("dhw_target", "Hot water target", 488, 541, 331, 0, "dhw"),
    ("h1_room", "H1 room target", 345, 387, 1001, 1, "h1"),
    ("h2_room", "H2 room target", 262, 468, 753, 1, "h2"),
)
CIRCUITS = {"h1", "h2", "dhw"}


def _console_points(values, data):
    for key, name, _, _, _, _, circuit in CONSOLE:
        value = values.get(key)
        if key in CIRCUITS:
            yield Point(key, name, bool(value) if value in (0, 1) else None, binary=True)
        else:
            if circuit and values.get(circuit) != 1:
                value = None
            if value is not None and not -50 <= value <= 150:
                value = None
            setting = None
            if data["profile"] in SERIAL_SETTINGS and data.get("allow_writes") is True and key in ("h1_room", "h2_room"):
                from .drivers.serial_controls import LOW, HIGH, valid_target
                setting = Setting(LOW, HIGH, 0.1)
                if not valid_target(value):
                    value = None
            yield Point(key, name, value, "°C", setting=setting)


def usb(data):
    s203 = data["profile"] == "s203_usb"
    with c203_usb.Session(data["device"]) as session:
        if s203:
            console = s203_usb.Console(session.usb)
            identity = (console.cmd("GETVALUE 1 28"), console.cmd("GETVALUE 1 12"))
            if identity != ("S203 16M", "3.0.10"):
                raise ValueError("Expected S203 16M 3.0.10")
        else:
            identity = tuple(session.struct(1, prop)["value"] for prop in (28, 12))
            if identity != ("C203", "1.5.4"):
                raise ValueError("Expected C203 1.5.4")
        values = {}
        for key, _, c_obj, s_obj, *_ in CONSOLE:
            if s203:
                result = console.get(s_obj, 85)
                if not result or (result["object"], result["property"]) != (s_obj, 85):
                    raise OSError("Missing or mismatched S203 reply")
                value = float(result["value"]) if result["flag"] == 0 else None
            else:
                result = session.struct(c_obj, 85)
                value = result["value"] if result["flags"] == 0 else None
            if isinstance(value, (int, float)) and math.isfinite(value):
                values[key] = value
    return _console_points(values, data)


def rtu(data):
    values = {}
    device = {"port": data["device"], "bridge": data["bridge"]}
    with c203_rtu.Reader(device, data["unit_id"]) as bus:
        for key, _, _, _, address, decimals, _ in CONSOLE:
            count = 1 if key in CIRCUITS else 2
            words = bus.read(address - 1, count)
            raw = b"".join(w.to_bytes(2, "big") for w in words)
            values[key] = int.from_bytes(raw, "big", signed=count == 2) / 10**decimals
    return _console_points(values, data)


def native(data):
    with SerialClient(data["device"]) as client:
        sample = client.snapshot()
    for field in EH201V.fields:
        yield Point(field.key, field.name, sample["points"][field.key]["value"],
                    field.unit, binary=bool(field.mask))
        fault_key = f"{field.key}_fault"
        if fault_key in sample["sensor_faults"]:
            yield Point(fault_key, field.name + " sensor fault",
                        sample["sensor_faults"][fault_key], binary=True, device_class="problem")


def eh203_native(data):
    gt = data["profile"] == GT_PROFILE
    for key, reading in eh203.snapshot(data["device"], gt=gt).items():
        fault = key.endswith("_fault")
        hours = reading.unit == "h"
        yield Point(key, reading.name, reading.value, reading.unit,
                    binary=fault or key == "message_hint" or isinstance(reading.value, bool),
                    device_class="problem" if fault else "duration" if hours else None,
                    state_class="total_increasing" if hours else None,
                    attributes={"quality": reading.quality} if gt else None)


def eh800(data):
    usb_identity.verify_eh800(data)
    readings = OumanUSB(data["device"]).measurements()
    if len(readings) != 28:
        raise OSError("Incomplete EH-800 measurement list")
    for index, (value, unit) in enumerate(readings, 1):
        binary = unit.lower() == "dig"
        if binary:
            value = bool(value) if value in (0, 1) else None
        unit = {"dig": None, "c": "°C", "%": "%"}[unit.lower()]
        yield Point(f"measurement_{index}", EH800_NAMES.get(index, f"Measurement {index}"),
                    value, unit, binary=binary)


def eh800_settings(data, read=True):
    """The L1 settings. Each one is a command of its own and takes about a second."""
    usb = OumanUSB(data["device"])
    silent = 0
    for number, name, low, high, step, scale in EH800_SETTINGS:
        value = None
        if read and silent < MAX_SILENT:
            try:
                value = signed(usb.get_property(number)[4]) / scale
                silent = 0
            except (OSError, RuntimeError):
                silent += 1
        setting = Setting(low / scale, high / scale, step / scale) if data.get("allow_writes") is True else None
        yield Point(f"setting_{number}", name, value, "°C" if scale == 10 else None, setting=setting)


def eh800_property(key):
    for number, _, _, _, _, scale in EH800_SETTINGS:
        if key == f"setting_{number}":
            return number, scale
    raise ValueError("Unknown setting")


def eh800_write(data, key, value, expected):
    usb_identity.verify_eh800(data)
    number, scale = eh800_property(key)
    raw = round(value * scale)
    if raw / scale != value:
        raise ValueError("Unsupported setting precision")
    reply = OumanUSB(data["device"]).property(number, raw, round(expected * scale))
    return signed(reply[4]) / scale


def tcp_client(data, audit=None):
    return modbus.Client(data["host"], data["port"], data["unit_id"],
                         3 if data["profile"] in OUFLEX_MODELS else 2, audit)


def tcp(data):
    model = data["profile"]
    points = registers(model, data["firmware"])
    bus = tcp_client(data)
    if model.startswith("EH-") and bus.read(400, 1, 3) != [0]:
        raise OSError("MODBUS-200 is synchronizing")
    if model.startswith("EH-") and data.get("allow_writes") is True:
        ouman_203.verify_modbus200(bus, model, data["firmware"])
    for p in points:
        try:
            words = bus.read(p.address - 1, p.count, 3)
        except modbus.ModbusError as err:
            if err.exception_code != 2:
                raise
            value = None
        else:
            raw = b"".join(w.to_bytes(2, "big") for w in words)
            value = int.from_bytes(raw, "big", signed=p.kind.startswith("s")) / 10**p.decimals
            if (p.writable and not p.minimum <= value <= p.maximum
                    or p.unit == "%" and not 0 <= value <= 100
                    or p.unit == "°C" and not -60 <= value <= 150):
                value = None
        setting = None
        if p.writable and data.get("allow_writes") is True:
            setting = Setting(p.minimum, p.maximum, 10 ** -p.decimals)
        yield Point(p.key, p.name, value, p.unit, setting=setting)


def ouflex_session(data, audit=None):
    """The points of this controller, and the rules for what may be written to them."""
    doc, points = ouflex_map(data["map_json"])
    if data.get("selected_points"):
        points = [p for p in points if p.key in data["selected_points"]]
    bus = tcp_client(data, audit)
    if data["profile"] == "ouflex_a":
        # A map alone cannot distinguish the two generations. Verify before
        # polling any mapped addresses, including after a controller swap.
        try:
            identity = bus.identify()["objects"]
        except modbus.ModbusError as err:
            raise OuflexIdentityError from err
        if (identity.get("0", "").strip().casefold() != "ouman" or
                identity.get("1", "").strip().casefold() != "ouflex a"):
            raise OuflexIdentityError
    enabled = data["profile"] == "ouflex" and data.get("allow_writes") is True
    return Session(bus, doc, points, {}, enabled, mapped_controls=True)


def ouflex_setting(session, p):
    try:
        session.permitted(p.key)
    except ValueError:
        return None
    return Setting(p.minimum, p.maximum, 10 ** -p.decimals, p.entity, p.enums or None)


def ouflex(data):
    session = ouflex_session(data)
    silent = missing = 0
    for p in session.points.values():
        setting = ouflex_setting(session, p)
        binary = setting is None and p.entity in ("binary_sensor", "alarm", "switch")
        value = attributes = None
        if silent == MAX_SILENT:
            attributes = {"error": "Not read: the controller stopped answering"}
        else:
            try:
                words = session.client.read(p.offset, p.count, p.function)
                silent = 0
                value = pointmap.decode(words, p)
            except (OSError, ValueError, modbus.ModbusError) as err:
                code = getattr(err, "exception_code", None)
                attributes = {"error": NO_REGISTER if code == 2 else str(err)}  # Shown in the diagnostics
                missing += code == 2
                # Any other Modbus exception is a reply: only this point is missing.
                silent = silent + 1 if code is None or code in GATEWAY_ERRORS else 0
        if binary and value is not None:
            if p.entity == "alarm":
                attributes = pointmap.alarm_state(value, p.metadata.get("alarm_masks"))
                value = attributes["active"]
            else:
                value = bool(value)
        yield Point(p.key, p.name, value, p.unit, binary=binary, setting=setting, attributes=attributes)
    # The description on a controller can be from an earlier application. On a bench unit 176 of its
    # 240 registers were gone after a restore, and 28 of the others belonged to something else.
    # A few wrong addresses in a short map of one's own only make those points unavailable.
    if missing >= 5 and missing * 4 > len(session.points):
        raise MapMismatch(f"The point map is not for the application on the controller: {missing} of "
                          f"{len(session.points)} registers do not exist. Read or paste a new map")


def journal(path):
    """Log each step of an Ouflex write. A failure to log stops the write before it is sent."""
    def add(event):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    return add


def airfi_points(data):
    values = airfi.snapshot(tcp_client(data))
    for key, name in airfi.TEMPERATURES.items():
        yield Point(key, name, values[key], "°C")
    for key, name in airfi.FLAGS.items():
        yield Point(key, name, values[key], binary=True)
    for key, (_, name) in airfi.PRESETS.items():
        yield Point(key, name, values[key], "%")
    for key, name in airfi.OTHER.items():
        setting = None
        if key == "fan_level" and data.get("allow_writes") is True:
            setting = Setting(1, 5, 1, "select", airfi.LEVELS)
        unit = {"humidity": "%", "bypass_delay": "min"}.get(key)
        yield Point(key, name, values[key], unit, setting=setting)


def poll(data):
    readers = {"airfi60": airfi_points, "eh800": eh800, "eh201v": native, "eh203_native": eh203_native,
               GT_PROFILE: eh203_native, "c203_usb": usb, "s203_usb": usb,
               "c203_rtu": rtu, "ouflex": ouflex, "ouflex_a": ouflex}
    profile = data["profile"]
    reader = tcp if profile in TCP_MODELS else readers[profile]
    points = {p.key: p for p in reader(data)}
    if not any(p.value is not None for p in points.values()):
        raise OSError("No usable measurements")
    return points


def comparable(data):
    """Settings whose value can be checked on the panel before changes are allowed: key -> name.

    Prefer numeric settings. For a switch or list, show the codes to enter alongside its name.
    """
    profile = data["profile"]
    if profile not in CONTROLLABLE:
        return None
    if profile in SERIAL_SETTINGS:
        return {key: name for key, name, *_ in CONSOLE if key in ("h1_room", "h2_room")}
    if profile == "airfi60":
        return {"fan_level": "Current fan level (1 to 5)"}
    if profile == "eh800":
        return {f"setting_{number}": name for number, name, *_ in EH800_SETTINGS}
    if profile == "ouflex":
        session = ouflex_session({**data, "allow_writes": True})
        settings = [p for p in session.points.values() if ouflex_setting(session, p)]
        numbers = {p.key: f"{p.name} ({p.address})" for p in settings if p.entity == "number"}
        if numbers:
            return numbers
        choices = {}
        for p in settings:
            codes = p.enums or {"0": "Off", "1": "On"}
            legend = ", ".join(f"{code} = {label}" for code, label in codes.items())
            choices[p.key] = f"{p.name} ({p.address}) · {legend}"
        return choices or None
    return {p.key: p.name for p in ouman_203.settings(profile, data["firmware"])}


def reading(data, key):
    """One fresh value of a setting. The Modbus models are identified first."""
    data = {**data, "allow_writes": True}
    if data["profile"] in SERIAL_SETTINGS:
        if key not in comparable(data):
            raise ValueError("Select an H1 or H2 room target")
        value = poll(data)[key].value
        if value is None:
            raise ValueError("No current room target for this circuit")
        return value
    if data["profile"] == "airfi60":
        values = airfi.snapshot(tcp_client(data))
        if key != "fan_level" or not values["fan_level"] or values["fan_level"] != values["fan_request"]:
            raise ValueError("Verify a stable Airfi fan level from 1 to 5")
        return values["fan_level"]
    if data["profile"] == "eh800":
        usb_identity.verify_eh800(data)
        number, scale = eh800_property(key)
        return signed(OumanUSB(data["device"]).get_property(number)[4]) / scale
    if data["profile"] == "ouflex":
        session = ouflex_session(data)
        point = session.permitted(key)
        raw, value = session.read(key)
        if point.entity == "select" and int(value) != value:
            raise ValueError("Invalid selection on controller")
        if pointmap.encode(value, point) != raw:
            raise ValueError("Invalid setting on controller")
        return value
    return poll(data)[key].value


def write(data, key, value, expected):
    """Change one setting. Every driver reads it first, writes once and reads it back."""
    if data["profile"] not in CONTROLLABLE or data.get("allow_writes") is not True:
        raise ValueError("Writes are disabled")
    if data["profile"] in SERIAL_SETTINGS:
        from .drivers.serial_controls import change
        return change(data, CONSOLE, key, value, expected, journal(data["journal"]))
    if data["profile"] == "airfi60":
        if key != "fan_level":
            raise ValueError("Only the ordinary Airfi fan level is available in Home Assistant")
        return airfi.change(tcp_client(data), key, value, expected=expected, confirmed=True)
    if data["profile"] == "eh800":
        return eh800_write(data, key, value, expected)
    if data["profile"] == "ouflex":
        session = ouflex_session(data, journal(data["journal"]))
        return session.write(key, value, expected=expected)["interpreted"]
    return ouman_203.write_setting(tcp_client(data), data["profile"], data["firmware"],
                                    key, value, expected=expected)
