"""Model-specific interpretation, independent of the wire codec."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .protocol import ProtocolError

BAD_SENSOR_WORD = 0x865A


@dataclass(frozen=True)
class Field:
    key: str
    name: str
    address: int
    unit: str | None = None
    size: int = 2
    signed: bool = False
    divisor: int = 1
    mask: int = 0
    kind: str = "measurement"

    def decode(self, payload: bytes):
        if len(payload) != self.size:
            raise ProtocolError(f"Unexpected payload size for ID {self.address}")
        word = int.from_bytes(payload, "big")
        if self.mask:
            return bool(word & self.mask), "verified_route"
        if self.unit == "°C":
            if word == BAD_SENSOR_WORD:
                return None, "sensor_fault_marker"
            if word == 0 and self.key != "dhw_supply":
                return None, "zero_ambiguous"
        if self.unit == "%" and word > 100:
            return None, "outside_documented_scale"
        raw = int.from_bytes(payload, "big", signed=self.signed)
        return (raw / self.divisor if self.divisor != 1 else raw), "verified_route"


@dataclass(frozen=True)
class Profile:
    model: str
    wire_model: str
    fields: tuple[Field, ...]
    reference_id: int
    settings_ids: tuple[int, ...]

    @property
    def addresses(self):
        return tuple(dict.fromkeys(point.address for point in self.fields))


def temperature(key, label, address):
    return Field(key, label, address, "°C", signed=True, divisor=100)


EH201V = Profile("EH-201/V", "201V", (
    temperature("dhw_supply", "Domestic hot water supply", 24),
    temperature("dhw_return", "Domestic hot water circulation", 25),
    temperature("measurement_9", "Measurement 9", 33),
    temperature("measurement_10", "Measurement 10", 34),
    temperature("measurement_11", "Measurement 11", 41),
    Field("status_word", "Controller status word", 45, kind="diagnostic"),
    Field("digital_input_1", "Digital input 1", 45, mask=1),
    Field("digital_input_2", "Digital input 2", 45, mask=2),
    Field("relay_1", "Relay 1", 45, mask=8),
    Field("relay_2", "Relay 2", 45, mask=16),
    Field("dhw_valve_position", "Domestic hot water valve position", 51, "%", size=1),
), 24, (16,))
PROFILES = {EH201V.wire_model: EH201V}


@dataclass(frozen=True)
class Identity:
    wire_model: str
    firmware: str
    build_date: str
    serial_number: int

    def public(self):
        return {"model": PROFILES[self.wire_model].model,
                "firmware": self.firmware, "build_date": self.build_date}


def identity(payload: bytes) -> Identity:
    if len(payload) != 31:
        raise ProtocolError("Unexpected device information size")
    try:
        model = payload[4:8].decode("ascii")
        build = payload[9:18].decode("ascii")
    except UnicodeDecodeError as error:
        raise ProtocolError("Invalid device information text") from error
    if model not in PROFILES:
        raise ProtocolError(f"Unsupported native Ouman model {model!r}")
    version, revision = divmod(payload[8], 100)
    return Identity(model, f"{version}.{revision:02}", build,
                    int.from_bytes(payload[:4], "little"))


def controller_time(payload: bytes) -> str:
    if len(payload) != 7:
        raise ProtocolError("Unexpected controller clock size")
    try:
        minute = datetime(int.from_bytes(payload[:2], "big"), *payload[2:6])
    except ValueError as error:
        raise ProtocolError("Invalid controller clock") from error
    # The controller can show the second 60 for a moment before its minute changes.
    if payload[6] > 60:
        raise ProtocolError("Invalid controller clock")
    return (minute + timedelta(seconds=payload[6])).isoformat()


def profile_values(profile: Profile, blocks: dict[int, bytes]):
    points = {}
    for field in profile.fields:
        payload = blocks.get(field.address)
        value, quality = None, "missing_response"
        if payload is not None:
            try:
                value, quality = field.decode(payload)
            except ProtocolError:
                quality = "invalid_payload"
        points[field.key] = {"value": value, "quality": quality,
                             "raw": payload.hex(" ").upper() if payload is not None else None}
    return points


def sensor_faults(profile: Profile, points):
    """Surface evidence for known fault words. A zero optional input is ambiguous."""
    return {f"{field.key}_fault": (
        True if points[field.key]["quality"] == "sensor_fault_marker" else
        False if points[field.key]["quality"] == "verified_route" else None
    ) for field in profile.fields if field.unit == "°C"}
