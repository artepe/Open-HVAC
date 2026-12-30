"""Only the explicit capture, check and apply commands can open a serial port."""
from __future__ import annotations

import re
from pathlib import Path
import sys
import time

from .project import EXPECTED, Source, identity

SIZES = {"objects.dat": 3192, "objects.ini": 0, "L1_week.tpg": 400, "trend.log": 31704}


def open_service(port):
    """Reuse the Service Pro identification, one-shot writer and private journal."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service_pro" / "service"))
    from eh800_tool import EH800
    service = EH800(Path.home() / ".openhvac" / "advanced")
    if not port:
        raise ValueError("Select the service port")
    return service, service._dev({"port": port})


def device_info(device):
    # A previous XModem transfer can leave "Bytes Transmitted" in the
    # next read. Repeat only DEVINFO and never merge partial identities.
    for attempt in range(3):
        if attempt:
            time.sleep(.6)
        reply = device._command("DEVINFO", wait=.52, retries=1)
        if reply.count("Serial Number:") == 2 and "Kohde:" in reply and "Device:" in reply:
            identity(reply)
            return reply
    raise ValueError("Incomplete EH-800B identity reply")


def capture(device, path: Path, otr=False):
    """Only request these specific files from the matched device. Keep raw exports private."""
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    info = device_info(device)
    key = identity(info)
    listing = device._command("LIST")
    sizes = dict(SIZES)
    if otr:
        sizes["trend.otr"] = 1  # firmware generates these two pseudo-files on request
    for name, size in sizes.items():
        matches = re.findall(r"(?m)^\d{2}\.\d{2}\.\d{4}[ \t]+\d+:\d+[ \t]+"
                             + re.escape(name) + r"[ \t]+(\d+)[ \t]*\r?$", listing)
        if matches != [str(size)]:
            raise ValueError(f"Unexpected or missing LIST entry for {name}")
    for name, size in sizes.items():
        data = device.download_from_device(name, retries=1)
        if not data or len(data) % 128:
            raise ValueError(f"Incomplete XModem transfer of {name}")
        if size in (0, 1):
            payload = data.rstrip(b"\x1a")
            if not payload or len(data) - len(payload) >= 128:
                raise ValueError(f"Unexpected padding on {name}")
        else:
            pad = (-size) % 128
            if len(data) != size + pad or data[size:] != b"\x1a" * pad:
                raise ValueError(f"Invalid length or padding on {name}")
            payload = data[:size]
        (path / name).write_bytes(payload)
        # The EH-800 can send transfer status after EOT. Let the following
        # serial command drain that status before it requests its own reply.
        time.sleep(1.0)
    if identity(device_info(device)) != key:
        raise ValueError("USB device changed during capture")
    (path / "DEVINFO.txt").write_bytes(info.encode("latin1"))
    return Source.load(path)


def verify_live(source, device):
    if identity(device_info(device)) != source.device:
        raise ValueError("Wrong controller for this capture")
    source.profile()
    for row in source.rows:
        if row.pid in EXPECTED:
            expected = dict(id=row.pid, name=row.name, min=row.low, max=row.high, value=row.value)
            if device.get_property(row.pid) != expected:
                raise ValueError(f"Live property {row.pid} differs from the export. Capture again")


def single_change(source, project):
    week, changes = source.build(project)
    if week != source.week or len(changes) != 1:
        raise ValueError("Select exactly one L1 curve change and leave the week untouched")
    if changes[0]["expected"] % 10:
        raise ValueError("The original point cannot be restored in whole degrees")
    return changes[0]


def apply_one(source, project, confirmation, service, device):
    """No scheduler, mode, limit, file transfer, or firmware writes. No retries."""
    change = single_change(source, project)
    pid, before, after = change["id"], change["expected"], change["requested"]
    if confirmation != f"{pid}:{before}:{after}":
        raise ValueError("Confirm the exact property and both raw readings")
    verify_live(source, device)
    if identity(device_info(device)) != source.device:
        raise ValueError("Controller changed")
    row = next(r for r in source.rows if r.pid == pid)
    expected = dict(id=pid, name=row.name, min=row.low, max=row.high, value=before)
    if device.get_property(pid) != expected:
        raise ValueError("Selected point changed during review")
    # Service Pro logs intent before the single SET and verifies with an independent GET.
    result = service._write_property(device, dict(kind="property", id_prop=pid, name=row.name,
                                                 previous=before, written=after, min=row.low, max=row.high))
    if (result["result"] != "ok" or result["name"] != row.name or result["readback"] != after
            or result["min"] != row.low or result["max"] != row.high):
        raise OSError("Unconfirmed change. Inspect the panel before another operation")
    return change
