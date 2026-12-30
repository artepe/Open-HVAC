"""Read-only identification for Ouman USB discovery. Run in the executor."""
from __future__ import annotations

from glob import glob
from hashlib import sha256
from os.path import realpath
import re

from serial.tools import list_ports

from .drivers import c203_usb, s203_usb
from .drivers.ouman import OumanUSB

EH800 = (0xEB03, 0x0920)
APPLICATIONS = {("C203", "1.5.4"): "c203_usb", ("S203 16M", "3.0.10"): "s203_usb"}


class UnsupportedUSB(ValueError):
    """No unambiguous supported controller identity."""


def available_port(device, configured):
    """Compare live paths, including aliases used by existing manual entries."""
    port = realpath(device)
    if not device.startswith("/dev/") or not port.startswith("/dev/"):
        raise UnsupportedUSB
    if any(realpath(other) == port for other in configured):
        return None
    return port


def _check_port(port, product):
    # A discovery event can be stale by the time the executor runs.
    if not any(p.device == port and (p.vid, p.pid) == product for p in list_ports.comports()):
        raise OSError("USB device disconnected or changed")


def _eh800(port):
    _check_port(port, EH800)
    text = OumanUSB(port)._command("DEVINFO", wait=0.52, retries=1)
    # The actuator has a separate Serial Number. Do not retain it, the raw
    # controller number, MAC address or site name in the config entry.
    header = re.split(r"(?im)^\s*Actuator\s*:", text, maxsplit=1)[0]
    models = re.findall(r"(?im)^\s*Device:\s*OUMAN\s+(EH-800B?)\s+V(\d+\.\d+(?:\.\d+)?)\s*$", header)
    numbers = re.findall(r"(?im)^\s*Serial Number:\s*([0-9]{8})\s*$", header)
    if len(models) != 1 or len(numbers) != 1 or numbers[0] in ("00000000", "99999999"):
        raise UnsupportedUSB
    model, version = models[0]
    uid = "eh800:" + sha256(numbers[0].encode("ascii")).hexdigest()
    return dict(profile="eh800", device=port, model=model.upper(), firmware=version, usb_id=uid)


def verify_eh800(data):
    """A different controller can inherit the same tty after a disconnect."""
    if "usb_id" in data:
        current = _eh800(data["device"])
        if any(data.get(key) != value for key, value in current.items()):
            raise UnsupportedUSB("The USB controller or version changed")


def identify(port, info):
    """Use only the two Ouman USB interfaces advertised in the manifest."""
    if (info.vid, info.pid) == ("EB03", "0920") and (info.manufacturer or "").lower().startswith("ouman"):
        return _eh800(port)
    if (info.vid, info.pid) != ("2764", "1770") or "ouman" not in (info.description or "").lower():
        raise UnsupportedUSB
    # COM5 USB serials can repeat. Follow a physical socket through tty
    # renumbering where possible. Session also checks the live VID and PID.
    device = next((p for p in sorted(glob("/dev/serial/by-path/*")) if realpath(p) == port), port)
    with c203_usb.Session(port) as session:
        console = s203_usb.Console(session.usb)
        identity = console.cmd("GETVALUE 1 28"), console.cmd("GETVALUE 1 12")
    if identity not in APPLICATIONS:
        raise UnsupportedUSB
    return dict(profile=APPLICATIONS[identity], device=device, model=identity[0], firmware=identity[1])
