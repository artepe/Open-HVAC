"""Modbus registers for the Ouman EH-201, EH-203, A203, S203 and C203 from Ouman's documents.

Addresses are stored one-based, as in the tables. Not yet tested on hardware.
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class Register:
    key: str
    name: str
    address: int
    kind: str = "s16"
    decimals: int = 1
    unit: str | None = "°C"
    minimum: float | None = None
    maximum: float | None = None
    writable: bool = False
    area: str = "holding"  # holding (FC03) or input (FC04)
    offset: float = 0.0  # Read-only engineering-unit correction, e.g. centikelvin
    invalid_raw_values: tuple[int, ...] = ()  # Raw values that mean no data

    @property
    def count(self):
        return 2 if self.kind in ("s32", "u32") else 1

def temp(key: str, name: str, address: int) -> Register:
    return Register(key, name, address)

# Verified model + firmware register tables from Ouman documentation.
# These are conservative *subsets* of the PDF, not full point databases.
VERSIONS = {"A203": "2.0.2", "S203": "3.0.10", "C203": "3.0.10"}
SOURCES = {
    "A203": "https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/A203/v202/A203_2.0.2_Modbus_fi-FI.pdf",
    "S203": "https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/S203%2016MBModbus_FI.pdf",
    "C203": "https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v3010/C203_3.0.10_Modbus_fi.pdf",
}
BASE = [
    temp("outdoor", "Outdoor temperature", 201),
    temp("l1_supply", "L1 supply water temperature", 202),
    temp("l1_return", "L1 return water temperature", 203),
    temp("l2_supply", "L2 supply water temperature", 205),
    temp("dhw_supply", "Domestic hot water supply", 208),
    temp("dhw_return", "Domestic hot water recirculation", 209),
]
PROFILE_MAPS = {
    "A203": BASE + [
        Register("l1_room_target", "L1 room temperature setpoint", 818, "s16", 1, "°C", 5, 50, True),
        Register("l2_room_target", "L2 room temperature setpoint", 905, "s16", 1, "°C", 5, 50, True),
    ],
    "S203": BASE + [
        Register("l1_room_target", "L1 room temperature setpoint", 793, "s16", 1, "°C", 5, 50, True),
        Register("l2_room_target", "L2 room temperature setpoint", 713, "s16", 1, "°C", 5, 50, True),
    ],
    "C203": BASE + [
        Register("l1_room_target", "L1 room temperature setpoint", 585, "s16", 1, "°C", 5, 50, True),
        Register("l2_room_target", "L2 room temperature setpoint", 751, "s16", 1, "°C", 5, 50, True),
    ],
}
# Unlike newer A203/S203 documentation, this official EH-200 table starts
# at register ZERO (year is address 0). Subtract one from
# Register.address for the wire address.
# The table is not compatible with the EH-800(B), A203, S203 or C203 maps.
EH203_SOURCE = "https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf"


def eh203_register(key: str, name: str, documented_address: int,
                   *, decimals: int = 2, unit: str | None = "°C") -> Register:
    """Convert an official EH-200 zero-based address to one-based numbering."""
    kind = "s16" if unit == "°C" else "u16"
    return Register(key, name, documented_address + 1, kind, decimals, unit)


# Measurement scaling follows the manufacturer's two-decimal temperature
# range (e.g. -50.00 .. +50.00 C). Valve position is integral percent.
# Alarm/status words are exposed RAW, not misleading interpreted alerts.
# The manual lists all of these as readable with FC03.
EH203_READ_ONLY = (
    eh203_register("outdoor", "Outdoor temperature", 231),
    eh203_register("l1_supply", "H1 supply water temperature", 232),
    eh203_register("l1_room", "H1 room temperature", 233),
    eh203_register("l1_return", "H1 return water temperature", 234),
    eh203_register("dhw", "Domestic hot water temperature", 235),
    eh203_register("dhw_anticipation", "Domestic hot water anticipation", 236),
    eh203_register("l2_supply", "H2 supply water temperature", 237),
    eh203_register("measurement_6", "Measurement 6 temperature", 238),
    eh203_register("measurement_9", "Measurement 9 temperature", 239),
    eh203_register("measurement_10", "Measurement 10 temperature", 240),
    eh203_register("measurement_11", "Measurement 11 temperature", 241),
    eh203_register("l1_valve", "H1 valve position", 242, decimals=0, unit="%"),
    eh203_register("l2_valve", "H2 valve position", 243, decimals=0, unit="%"),
    eh203_register("dhw_valve", "Domestic hot water valve position", 244, decimals=0, unit="%"),
    eh203_register("digital_states_raw", "Digital states (raw bitmask)", 253, decimals=0, unit=None),
    eh203_register("alarms_254_raw", "Alarms register 254 (raw bitmask)", 254, decimals=0, unit=None),
    eh203_register("alarms_255_raw", "Alarms register 255 (raw bitmask)", 255, decimals=0, unit=None),
    eh203_register("general_alarm_raw", "General alarm (raw bitmask)", 272, decimals=0, unit=None),
)


def eh203_profile(firmware: str) -> list[Register]:
    """Documented, monitoring-only EH-203 Modbus subset.

    Firmware must be supplied explicitly; versions before 1.22 and unknown
    major releases require a site-specific, read-only custom profile.
    v2.0-only points (290-292, 308-311) are deliberately not assumed,
    because their value scaling has not been hardware-verified.
    """
    match = re.fullmatch(r"([12])\.(\d{1,2})(?:[A-Za-z])?", firmware.strip())
    if not match:
        raise ValueError("EH-203 requires its documented 1.x/2.x firmware version (e.g. 2.18c)")
    major, minor = int(match.group(1)), int(match.group(2))
    if major == 1 and minor < 22:
        raise ValueError("EH-203 versions before 1.22 require a verified custom register profile")
    return list(EH203_READ_ONLY)


def _setting(key, name, offset, low, high):
    return Register(key, name, offset + 1, "s16", 1, "°C", low, high, True)


_H1 = _setting("l1_room_target", "H1 room temperature", 143, 5, 45)
_H2 = _setting("l2_room_target", "H2 room temperature", 148, 5, 45)
_HW = _setting("dhw_target", "Domestic hot water setting", 172, 5, 95)
_LEGACY = {"EH-201/V": (_HW,), "EH-201/L": (_H1,), "EH-203": (_H1, _H2, _HW)}


def settings(model, firmware):
    """Return only model-specific settings. Never infer the model from an address."""
    if model in VERSIONS:
        if firmware != VERSIONS[model]:
            raise ValueError("Firmware does not match the register table")
        return tuple(p for p in PROFILE_MAPS[model] if p.writable)
    if model == "EH-203":
        eh203_profile(firmware)
    elif model in ("EH-201/V", "EH-201/L"):
        if not isinstance(firmware, str) or not re.fullmatch(r"[12]\.\d{2}[a-zA-Z]?", firmware):
            raise ValueError("Identify EH-201 firmware first")
    else:
        raise ValueError("Unsupported controller")
    return _LEGACY[model]


def verify_modbus200(client, model, firmware):
    """Compare FC43 basic identification with the panel (MODBUS-200 manual, p. 24)."""
    identify = getattr(client, "identify", None)
    if not callable(identify):
        raise ValueError("An FC43-capable client is required for MODBUS-200 controls")
    response = identify()
    objects = response.get("objects") if isinstance(response, dict) else None
    if not isinstance(objects, dict) or not all(isinstance(objects.get(k), str) for k in ("0", "1", "2")):
        raise ValueError("Incomplete MODBUS-200 identification")
    vendor, product, version = (objects[k].strip().upper() for k in ("0", "1", "2"))
    # The card reports e.g. 201L and 144 for EH-201/L version 1.44.
    code = model.removeprefix("EH-").replace("/", "")
    if vendor != "OUMAN" or product not in (code, model):
        raise ValueError("MODBUS-200 controller model mismatch")
    panel = firmware.strip().upper()
    if version not in (panel, panel.replace(".", "")):
        raise ValueError("MODBUS-200 firmware mismatch")


def write_setting(client, model, firmware, key, value, *, expected):
    """Write one setpoint. Expected must be the current panel value in degrees C."""
    point = next((p for p in settings(model, firmware) if p.key == key), None)
    if point is None:
        raise ValueError("No writable setting for this model and key")

    def raw(number):
        if type(number) not in (int, float) or not point.minimum <= number <= point.maximum:
            raise ValueError("Outside documented setting range")
        scaled = Decimal(str(number)) * 10 ** point.decimals
        if scaled != scaled.to_integral_value():
            raise ValueError("Unsupported precision")
        return int(scaled)

    before, target = raw(expected), raw(value)
    offset = point.address - 1

    def read():
        if model in _LEGACY and client.read(400, 1, 3) != [0]:
            raise RuntimeError("MODBUS-200 is synchronizing. Check the panel")
        return client.read(offset, 1, 3)

    if read() != [before]:
        raise ValueError("Panel value, address or scaling mismatch")
    if target != before:
        if model in _LEGACY:
            verify_modbus200(client, model, firmware)
        client.write(offset, [target], function=6 if model in _LEGACY else 16)
        if read() != [target]:
            raise RuntimeError("Unconfirmed change. Inspect the panel before retrying")
    return target / 10 ** point.decimals
