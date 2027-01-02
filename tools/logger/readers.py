"""One read-only poll of an explicitly selected controller. No discovery or writes."""

from os.path import realpath
import re

from . import Point

MODELS = ("eh800", "eh203", "203gt", "eh201v")

# Stable names for identified positions in the fixed EH-800 MEASUREMENTS reply.
# See custom_components/ouman_eh800/eh800_names.py and docs/EH800B_USB_PROTOCOL.md.
_EH800_NAMES = {
    1: "l1_target",
    7: "l1_target_2",
    9: "l1_supply",
    10: "outdoor",
    11: "outdoor_adjusted",
    15: "l1_valve_calculated_position",
    16: "l1_valve_position",
    21: "outdoor_delayed",
    28: "digital_input_1",
}


def _eh800(port: str) -> dict[str, Point]:
    from serial.tools.list_ports import comports
    from custom_components.ouman_eh800.ouman import MEASUREMENT_COUNT, OumanUSB

    # As in USB discovery, don't send DEVINFO to an unrelated serial device.
    if not any((p.vid, p.pid) == (0xEB03, 0x0920) and realpath(p.device) == realpath(port)
               for p in comports()):
        raise ValueError("Expected an EH-800 or EH-800B USB device")
    usb = OumanUSB(port)
    info = usb._command("DEVINFO", wait=0.52, retries=1)
    # The actuator has its own number. Do not retain device or site details.
    header = re.split(r"(?im)^\s*Actuator\s*:", info, maxsplit=1)[0]
    models = re.findall(r"(?im)^\s*Device:\s*(.*?)\s*$", header)
    numbers = re.findall(r"(?im)^\s*Serial Number:\s*(.*?)\s*$", header)
    if (len(models) != 1 or not re.fullmatch(r"OUMAN\s+EH-800B?\s+V\d+\.\d+(?:\.\d+)?", models[0], re.I)
            or len(numbers) != 1 or not re.fullmatch(r"[0-9]{8}", numbers[0])
            or numbers[0] in ("00000000", "99999999")):
        raise ValueError("Missing or ambiguous EH-800 identity")
    try:
        readings = usb.measurements()
    except RuntimeError as err:
        # The driver reports a short list as RuntimeError, not a serial exception.
        if not str(err).startswith("Incomplete EH-800 MEASUREMENTS reply"):
            raise
        raise OSError("Incomplete EH-800 measurement list") from None
    if len(readings) != MEASUREMENT_COUNT:
        raise OSError("Incomplete EH-800 measurement list")

    points = {}
    for index, (value, unit) in enumerate(readings, 1):
        expected = "dig" if index == 28 else "%" if index in (15, 16, 25, 26) else "c"
        if unit.lower() != expected:
            raise ValueError("Unexpected EH-800 measurement layout")
        key = _EH800_NAMES.get(index, f"measurement_{index}")
        if expected == "dig":
            points[key] = Point(bool(value)) if value in (0, 1) else Point(None, "", "out_of_range")
        else:
            # Use the same temperature sanity envelope as the EH-203 reader.
            valid = 0 <= value <= 100 if expected == "%" else -60 <= value <= 150
            unit = "%" if expected == "%" else "°C"
            points[key] = Point(value, unit) if valid else Point(None, unit, "out_of_range")
    return points


def _eh201v(port: str) -> dict[str, Point]:
    from ouman_native.profile import EH201V
    from ouman_native.serial_client import Client

    with Client(port) as client:
        sample = client.snapshot()
        if client.profile != EH201V:
            raise ValueError("Expected an EH-201/V")
    points = {}
    for field in EH201V.fields:
        if field.kind != "measurement":
            continue
        data = sample["points"][field.key]
        points[field.key] = Point(data["value"], field.unit or "", data["quality"])
    return points


def _eh203(port: str, gt: bool) -> dict[str, Point]:
    from ouman_native.eh203 import snapshot

    points = {}
    for key, reading in snapshot(port, gt=gt).items():
        # Include measured values and status bits, never text, inferred heater
        # operation, device metadata or experimental message-status guesses.
        if reading.unit not in ("°C", "%", "h") and not key.startswith(("digital_input_", "relay_")):
            continue
        points[key] = Point(reading.value, reading.unit or "", reading.quality)
    return points


def read(model: str, port: str) -> dict[str, Point]:
    """Return one sample. A failed poll never exposes paths or private device data."""
    if model not in MODELS:
        raise ValueError("Unsupported logger model")
    if not port or port.strip().lower() in ("", "auto") or "://" in port:
        raise ValueError("Select an explicit local serial port")
    try:
        if model == "eh800":
            return _eh800(port)
        if model == "eh201v":
            return _eh201v(port)
        return _eh203(port, gt=model == "203gt")
    except OSError:
        raise OSError("Controller communication failed") from None
    except ValueError:
        raise ValueError("Invalid controller identity or response") from None
