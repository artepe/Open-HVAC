"""Supported combinations of controller, firmware and transport."""
from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address
import json
from os.path import realpath

from .drivers import ADVANCED, ouman_203
from .drivers.ounet import import_ounet
from .drivers.pointmap import load_map

TCP_MODELS = ("EH-201/V", "EH-201/L", "EH-203", *ouman_203.VERSIONS)
OUFLEX_MODELS = ("ouflex", "ouflex_a")
TCP_PROFILES = (*TCP_MODELS, *OUFLEX_MODELS, "airfi60")
UDP_PORTS = {"f1345": 10134, "f1355": 9999}
GT_PROFILE = "lampoassa_203gt"
PROFILES = {
    "airfi60": "Airfi Model 60 · Modbus TCP",
    GT_PROFILE: "Lämpöässä 203GT · RS-232 (experimental)",
    "eh800": "Ouman EH-800 / EH-800B · USB",
    "ouflex": "Ouman Ouflex · Modbus TCP",
    "ouflex_a": "Ouman Ouflex A · Modbus TCP (monitoring)",
    "eh201v": "Ouman EH-201/V · RS-232",
    "eh203_native": "Ouman EH-203 · RS-232 (experimental)",
    "c203_usb": "Ouman C203 1.5.4 · Mini USB",
    "c203_rtu": "Ouman C203 1.5.4 · Modbus RTU",
    "s203_usb": "Ouman S203 16M 3.0.10 · Mini USB",
    **{model: f"Ouman {model} · Modbus TCP" for model in TCP_MODELS if model.startswith("EH-")},
    **{model: f"Ouman {model} {version} · Modbus TCP"
       for model, version in ouman_203.VERSIONS.items()},
    "f1345": "NIBE F1345 · Service Pro (macOS)",
    "f1355": "NIBE F1355 · NibeGW",
}
SERIAL_SETTINGS = ("c203_usb", "c203_rtu", "s203_usb") if ADVANCED else ()
CONTROLLABLE = (*TCP_MODELS, "eh800", "ouflex", "airfi60", *SERIAL_SETTINGS)


@dataclass(frozen=True)
class Setting:
    """A value that can be changed, and the control Home Assistant shows for it."""
    minimum: float
    maximum: float
    step: float
    control: str = "number"  # number, select or switch
    choices: dict | None = None  # Raw value as text -> label, for a select


@dataclass(frozen=True)
class Point:
    key: str
    name: str
    value: float | int | bool | str | None
    unit: str | None = None
    binary: bool = False
    device_class: str | None = None
    state_class: str | None = None
    setting: Setting | None = None
    attributes: dict | None = None


def registers(model, firmware):
    settings = list(ouman_203.settings(model, firmware))
    if model in ouman_203.VERSIONS:
        return [p for p in ouman_203.PROFILE_MAPS[model] if not p.writable] + settings
    if model == "EH-203":
        return ouman_203.eh203_profile(firmware) + settings
    return settings


def ouflex_map(text):
    """The checked map document and its points."""
    try:
        doc, points = load_map(text)
    except (AttributeError, KeyError, TypeError, RecursionError) as err:
        raise ValueError("Invalid Ouflex map") from err
    if len(points) > 256:
        raise ValueError("At most 256 Ouflex points")
    return doc, points


def pasted_map(text):
    """Accept an Open-HVAC JSON map or the Ounet XML description. Returns a checked JSON map."""
    text = text.strip("\ufeff \r\n\t")
    if text.startswith("<"):
        text = json.dumps(import_ounet(text, firmware="unknown", source="Pasted Ounet XML"),
                          ensure_ascii=False)
    ouflex_map(text)
    return text


def connection(entry):
    """What a driver needs. The options replace the map and the selection given at setup."""
    data = {**entry.data, "allow_writes": entry.options.get("allow_writes") is True}
    data.update({key: entry.options[key] for key in ("map_json", "selected_points") if key in entry.options})
    if data["profile"] not in CONTROLLABLE:
        data["allow_writes"] = False
    if data["profile"] in OUFLEX_MODELS:
        data["firmware"] = json.loads(data["map_json"])["identity"]["firmware"]
    return data


def endpoint(data):
    """Validate before opening anything. Each serial line or UDP port has one owner."""
    profile = data["profile"]
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    if profile in UDP_PORTS:
        ip = IPv4Address(data["host"])
        if ip.is_unspecified or ip.is_multicast or int(ip) == 0xffffffff:
            raise ValueError("A single source address is required")
        return f"udp:{data['port']}"
    if profile in TCP_PROFILES:
        host = data["host"]
        if not host or any(c.isspace() or c in "/@" for c in host):
            raise ValueError("Expected a hostname or IP address")
        if profile in TCP_MODELS:
            registers(profile, data["firmware"])
        elif profile == "ouflex" and data["map_json"]:
            pasted_map(data["map_json"])
        return f"tcp:{host.lower()}:{data['port']}:{data['unit_id']}"
    path = realpath(data["device"])
    if not data["device"].startswith("/dev/") or not path.startswith("/dev/"):
        raise ValueError("Select an explicit local serial port")
    return f"serial:{path}"
