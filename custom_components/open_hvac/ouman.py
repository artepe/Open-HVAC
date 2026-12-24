"""Blocking controller operations. Each poll owns and closes its transport."""
from __future__ import annotations

import math

from . import ctc
from .drivers import c203_rtu, c203_usb, modbus, ouman_203, pointmap, s203_usb
from .drivers.ouman import OumanUSB
from .drivers.eh800_names import NAMES as EH800_NAMES
from .drivers.ouman_native import eh203
from .drivers.ouman_native.profile import EH201V
from .drivers.ouman_native.serial_client import Client as SerialClient
from .profiles import Point, TCP_MODELS, WRITABLE, ouflex_points, registers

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


def _console_points(values):
    for key, name, _, _, _, _, circuit in CONSOLE:
        value = values.get(key)
        if key in CIRCUITS:
            yield Point(key, name, bool(value) if value in (0, 1) else None, binary=True)
        else:
            if circuit and values.get(circuit) != 1:
                value = None
            if value is not None and not -50 <= value <= 150:
                value = None
            yield Point(key, name, value, "°C")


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
    return _console_points(values)


def rtu(data):
    values = {}
    device = {"port": data["device"], "bridge": data["bridge"]}
    with c203_rtu.Reader(device, data["unit_id"]) as bus:
        for key, _, _, _, address, decimals, _ in CONSOLE:
            count = 1 if key in CIRCUITS else 2
            words = bus.read(address - 1, count)
            raw = b"".join(w.to_bytes(2, "big") for w in words)
            values[key] = int.from_bytes(raw, "big", signed=count == 2) / 10**decimals
    return _console_points(values)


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
    for key, reading in eh203.snapshot(data["device"]).items():
        fault = key.endswith("_fault")
        yield Point(key, reading.name, reading.value, reading.unit,
                    binary=fault or isinstance(reading.value, bool),
                    device_class="problem" if fault else None)


def eh800(data):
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


def tcp_client(data):
    return modbus.Client(data["host"], data["port"], data["unit_id"])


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
        setting = p if p.writable and data.get("allow_writes") is True else None
        yield Point(p.key, p.name, value, p.unit, setting=setting)


def ouflex(data):
    bus = tcp_client(data)
    for p in ouflex_points(data["map_json"]):
        binary = p.entity in ("binary_sensor", "alarm", "switch")
        try:
            value = pointmap.decode(bus.read(p.offset, p.count, p.function), p)
        except modbus.ModbusError as err:
            if err.exception_code != 2:
                raise
            value = None
        if binary and value is not None:
            if p.entity == "alarm":
                value = pointmap.alarm_state(value, p.metadata.get("alarm_masks"))["active"]
            else:
                value = bool(value)
        yield Point(p.key, p.name, value, p.unit, binary=binary)


def heat_pump(data):
    return ctc.points(tcp_client(data), data)


def poll(data):
    readers = {"eh800": eh800, "eh201v": native, "eh203_native": eh203_native,
               "c203_usb": usb, "s203_usb": usb,
               "c203_rtu": rtu, "ouflex": ouflex, "ctc": heat_pump}
    profile = data["profile"]
    reader = tcp if profile in TCP_MODELS else readers[profile]
    points = {p.key: p for p in reader(data)}
    if not any(p.value is not None for p in points.values()):
        raise OSError("No usable measurements")
    return points


def write(data, key, value, expected):
    if data["profile"] not in WRITABLE or data.get("allow_writes") is not True:
        raise ValueError("Writes are disabled")
    if data["profile"] == "ctc":
        return ctc.write(tcp_client(data), data, key, value, expected)
    return ouman_203.write_setting(tcp_client(data), data["profile"], data["firmware"],
                                    key, value, expected=expected)
