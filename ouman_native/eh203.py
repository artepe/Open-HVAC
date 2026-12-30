"""Read-only native EH-203 and opt-in Lämpöässä 203GT readers."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from struct import unpack_from

from .eh203_alarms import message_hint
from .profile import BAD_SENSOR_WORD
from .protocol import ProtocolError, Rejected, read_response
from .serial_client import Client

# Decimal native indices. No alarm/event queue, discovery or arbitrary requests.
TEMPERATURES = {
    18: ("outdoor", "Outdoor temperature"),
    20: ("l1_supply", "L1 supply"),
    26: ("l2_supply", "L2 supply"),
    24: ("dhw_supply", "Hot water supply"),
    25: ("dhw_return", "Hot water circulation"),
}
SIZES = {1: 31, **dict.fromkeys(TEMPERATURES, 2), 45: 2, 49: 1, 50: 1, 51: 1,
         12: 31, 13: 31, 14: 31, 15: 31, 16: 31, 65: 31, 66: 31}

# Issue #115. The same indices have different meanings on other controllers.
GT_TEMPERATURES = {
    33: ("tank_top", "Tank top"),
    34: ("tank_bottom", "Tank bottom"),
    41: ("hot_gas", "Compressor hot gas"),
}
GT_COUNTERS = {
    59: ("compressor_hours", "Compressor run time"),
    58: ("heater_hours", "Electric heater run time"),
}
GT_SIZES = {k: v for k, v in SIZES.items() if k not in (65, 66)}
GT_SIZES.update(dict.fromkeys((*GT_TEMPERATURES, *GT_COUNTERS), 2))


@dataclass(frozen=True)
class Reading:
    name: str
    value: float | int | bool | str | None
    unit: str | None = None
    quality: str = "trend_map"


def native_data(frame: bytes, address: int) -> bytes:
    status = frame[1] if len(frame) >= 2 else 1
    return read_response(frame, address, alternate_status=status if status & 0x81 == 0 else None)


def response(frame: bytes, address: int, *, gt=False) -> bytes:
    """Trend treats status bit 0 as error. Also exclude request-class bytes."""
    sizes = GT_SIZES if gt else SIZES
    if address not in sizes:
        raise ProtocolError("Unexpected EH-203 ID")
    data = native_data(frame, address)
    if len(data) != sizes[address]:
        raise ProtocolError(f"Unexpected data length for ID {address}")
    return data


def identify(payload: bytes, *, gt=False) -> dict:
    # Keep every existing EH-203 caller (including the panel) strictly EH-203.
    if gt:
        if len(payload) != 31 or payload[4:9] != b"203T\x2f":
            raise ProtocolError("Expected a Lämpöässä 203GT identity (203T, version byte 47)")
        return {"model": "EH-203T", "firmware": "0.47",
                "build_date": payload[9:18].rstrip(b"\x00 ").decode("ascii", "replace")}
    if len(payload) != 31 or payload[4:8] not in (b"203\0", b"203 "):
        raise ProtocolError("Expected an EH-203 identity")
    major, minor = divmod(payload[8], 100)
    if major not in (1, 2):
        raise ProtocolError("Unrecognized EH-203 firmware byte")
    return {"model": "EH-203", "firmware": f"{major}.{minor:02d}",
            "build_date": payload[9:18].rstrip(b"\x00 ").decode("ascii", "replace")}


def temperature(raw: int, optional: bool) -> tuple[float | None, str]:
    if raw == BAD_SENSOR_WORD:
        return None, "sensor_fault_marker"
    if optional and raw == 0:
        return None, "zero_ambiguous"
    value = (raw - 65536 if raw >= 32768 else raw) / 100
    if not -60 <= value <= 150:
        return None, "out_of_range"
    return value, "trend_map"


def _curve(block: bytes | None, settings: bytes) -> Reading:
    # Active three-point curves use a fixed zero-degree midpoint.
    if block is None:
        xs, ys = (-20, 0, 20), settings[:3]
        quality = "legacy_candidate"
    elif block[0] == 1:
        xs, ys = (-20, 0, 20), block[1:6:2]
        quality = "external_map"
    elif block[0] == 0:
        xs, ys = (-20, *unpack_from(">bbb", block, 6), 20), block[1:6]
        quality = "external_map"
    else:
        return Reading("Heating curve", None, quality="unknown_mode")
    if (any(a >= b for a, b in zip(xs, xs[1:])) or any(not 5 <= y <= 125 for y in ys)
            or block is not None and block[1:6:2] != settings[:3]):
        return Reading("Heating curve", None, quality="inconsistent_curve")
    points = ", ".join(f"{x}→{y}" for x, y in zip(xs, ys))
    return Reading("Heating curve (outdoor → supply, °C)", points, quality=quality)


def decode(blocks: dict[int, bytes], *, gt=False) -> dict[str, Reading]:
    """Decode a complete sample. None indicates unavailable data, never a fallback value."""
    sizes = GT_SIZES if gt else SIZES
    for address, size in sizes.items():
        if address in (65, 66) and address not in blocks:
            continue
        if len(blocks.get(address, b"")) != size:
            raise ProtocolError(f"Missing or invalid data for ID {address}")
    device = identify(blocks[1], gt=gt)
    points = {"firmware": Reading("Firmware", device["firmware"], quality="identity")}
    temperatures = {**TEMPERATURES, **GT_TEMPERATURES} if gt else TEMPERATURES
    for address, (key, name) in temperatures.items():
        raw = int.from_bytes(blocks[address], "big")
        value, quality = temperature(raw, address in (25, 26) or address in GT_TEMPERATURES)
        fault = {"sensor_fault_marker": True, "trend_map": False}.get(quality)
        if address in GT_TEMPERATURES and value is not None:
            quality = "panel_match"
        points[key] = Reading(name, value, "°C", quality)
        points[key + "_fault"] = Reading(name + " sensor fault marker", fault, quality=quality)

    status = int.from_bytes(blocks[45], "big")
    for bit, key in enumerate(("digital_input_1", "digital_input_2", "digital_input_3",
                               "relay_1", "relay_2")):
        points[key] = Reading(key.replace("_", " ").capitalize(), bool(status & (1 << bit)))

    if gt:
        for address, (key, name) in GT_COUNTERS.items():
            points[key] = Reading(name, int.from_bytes(blocks[address], "big"), "h", "panel_match")
        points["compressor_running"] = Reading("Compressor running (experimental)",
                                               points["relay_2"].value, quality="one_observed_stop")
        points["electric_heater_on"] = Reading("Electric heater on (unverified)",
                                               not points["relay_1"].value, quality="inferred_inverted")

    for circuit, name, address, offset in (("l1", "L1", 13, 1), ("l2", "L2", 13, 11),
                                            ("dhw", "Hot water", 16, 1)):
        target = unpack_from(">H", blocks[address], offset)[0] / 10
        key = circuit + ("_target" if circuit == "dhw" else "_room_target")
        label = name + (" target" if circuit == "dhw" else " room target")
        low, high = (5, 95) if circuit == "dhw" else (5, 45)
        source = "external_map" if circuit == "dhw" else "trend_map"
        points[key] = (Reading(label, target, "°C", source) if low <= target <= high
                       else Reading(label, None, "°C", "out_of_range"))

    for circuit, address, motor_offset, target_offset, curve_id in (
            ("l1", 12, 21, 14, 65), ("l2", 14, 17, 26, 66)):
        name = circuit.upper()
        motor = blocks[address][motor_offset]
        points[circuit + "_motor"] = Reading(name + " actuator type",
            {0: "three-state", 1: "0–10 V", 2: "2–10 V"}.get(motor), quality="external_map")
        target = blocks[15][target_offset]
        points[circuit + "_target"] = Reading(name + " calculated supply (candidate)",
            target if 0 < target <= 125 else None, "°C", "external_map")
        curve = _curve(None if gt else blocks.get(curve_id), blocks[address])
        points[circuit + "_curve"] = Reading(name + " " + curve.name, curve.value, quality=curve.quality)

    for address, circuit, name in ((49, "l1", "L1"), (50, "l2", "L2"), (51, "dhw", "Hot water")):
        command = blocks[address][0]
        quality = "trend_map"
        if command > 100:
            quality = "out_of_range"
        elif circuit != "dhw" and points[circuit + "_motor"].value not in ("0–10 V", "2–10 V"):
            quality = "no_voltage_mode"
        points[circuit + "_valve_command"] = Reading(name + " valve command",
            command if quality == "trend_map" else None, "%", quality)
    return points


def read_blocks(port: str, *, trace=None, identity_only=False, statuses=None, gt=False) -> dict[int, bytes]:
    """One bounded, paced session. The first request always checks the controller."""
    if not port or port == "auto":
        raise ValueError("Select an explicit EH-203 serial device")
    blocks = {}
    def observe(frame, address):
        data = response(frame, address, gt=gt)
        if statuses is not None:
            statuses[address] = frame[1]
        return data

    with Client(port, gap=0.5, trace=trace, strict=True, response_decoder=observe) as client:
        sizes = GT_SIZES if gt else SIZES
        for address, size in sizes.items():
            if address in (65, 66) and blocks[1][8] < 200:
                continue
            try:
                data = client.read(address)
            except Rejected:
                if address in (65, 66):
                    continue
                raise
            if len(data) != size:
                raise ProtocolError(f"Unexpected data length for ID {address}")
            blocks[address] = data
            if address == 1:
                identify(data, gt=gt)
                if identity_only:
                    return blocks
        if gt and client.read(1) != blocks[1]:
            raise ProtocolError("203GT identity changed during the sample")
    return blocks


def snapshot(port: str, *, trace=None, gt=False) -> dict[str, Reading]:
    statuses = {}
    blocks = read_blocks(port, trace=trace, statuses=statuses, gt=gt)
    points = decode(blocks, gt=gt)
    if gt:
        # The EH-203 message-status mask is unverified on this variant.
        return points
    # A match anywhere is evidence. A negative requires all returned blocks.
    hint = any(message_hint(hh) for hh in statuses.values())
    points["message_hint"] = Reading(
        "Trend message hint in sample (experimental)",
        hint if hint or statuses.keys() == blocks.keys() else None,
        quality="experimental_status_mask")
    return points


def main():
    parser = argparse.ArgumentParser(description="Read one native EH-203 or Lämpöässä 203GT sample")
    parser.add_argument("port", help="explicit local serial device")
    parser.add_argument("--model", choices=("eh203", "203gt"), default="eh203",
                        help="select the expected controller before opening the port (default: eh203)")
    parser.add_argument("--identity-only", action="store_true")
    parser.add_argument("--trace", type=Path, help="new private raw JSONL file including device ID")
    args = parser.parse_args()
    gt = args.model == "203gt"
    output = None

    def trace(utc, direction, data, address):
        if output is not None:
            row = dict(time=utc, direction=direction, id=address, hex=data.hex(" "))
            print(json.dumps(row), file=output, flush=True)

    try:
        if args.trace:
            import os
            output = open(args.trace, "x", opener=lambda path, flags: os.open(path, flags, 0o600))
        blocks = read_blocks(args.port, trace=trace, identity_only=args.identity_only, gt=gt)
        result = {"device": identify(blocks[1], gt=gt)}
        if not args.identity_only:
            result["points"] = {key: asdict(value) for key, value in decode(blocks, gt=gt).items()}
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        model = "Lämpöässä 203GT" if gt else "EH-203"
        parser.exit(1, f"{model} read failed: {error}\n")
    finally:
        if output is not None:
            output.close()


if __name__ == "__main__":
    main()
