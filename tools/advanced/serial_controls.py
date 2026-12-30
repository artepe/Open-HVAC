"""Advanced only. C203 1.5.4 and S203 16M 3.0.10 room targets, never arbitrary registers."""
from datetime import datetime, timezone
from decimal import Decimal
import math

from . import c203_rtu, c203_usb, s203_usb

# Ouman's C203 v154 and S203 v3010 maps, property 85. See docs/ADVANCED.md.
LOW, HIGH = 5, 50


def valid_target(value):
    return (type(value) in (float, int) and LOW <= value <= HIGH and math.isfinite(value)
            and (Decimal(str(value)) * 10) % 1 == 0)


def _struct(session, obj, prop):
    record = session.struct(obj, prop)
    if record["flags"] != 0:
        raise ValueError("Invalid controller status")
    return record["value"]


def _usb(data, point, enabled, value, expected, sending):
    with c203_usb.Session(data["device"], write=True) as session:
        if data["profile"] == "c203_usb":
            if (_struct(session, 1, 28), _struct(session, 1, 12)) != ("C203", "1.5.4"):
                raise ValueError("Expected C203 1.5.4")
            if _struct(session, enabled[2], 85) != 1:
                raise ValueError("Circuit disabled")
            return c203_usb.set_point(session, point, value, expected, sending)["value"]

        console = s203_usb.Console(session.usb, write=True)
        if (console.cmd("GETVALUE 1 28"), console.cmd("GETVALUE 1 12")) != ("S203 16M", "3.0.10"):
            raise ValueError("Expected S203 16M 3.0.10")
        active = console.get(enabled[3], 85)
        if not active or float(active["value"]) != 1:
            raise ValueError("Circuit disabled")
        # set_value checks the expected reading again after the log is synced.
        before = console.get(point["object"], 85)
        if not before or float(before["value"]) != expected:
            raise ValueError("Room target has changed")
        sending(expected)
        try:
            result = s203_usb.set_value(console, point, value, expected)
        except SystemExit as exc:
            raise ValueError("S203 setting could not be verified") from exc
        if not result["ok"]:
            raise OSError("Unconfirmed S203 write. Check the controller")
        return float(result["after"])


def change(data, console, key, value, expected, audit):
    profile = data["profile"]
    if (profile not in ("c203_usb", "s203_usb", "c203_rtu") or data.get("allow_writes") is not True
            or key not in ("h1_room", "h2_room") or not callable(audit)):
        raise ValueError("Room control disabled")
    if not valid_target(value) or not valid_target(expected) or value == expected:
        raise ValueError("Check room targets and precision")
    rows = {row[0]: row for row in console}
    _, name, c_obj, s_obj, address, decimals, circuit = rows[key]
    enabled = rows[circuit]
    point = dict(name=name, writable=True, objectid=c_obj, propertyid=85, object=s_obj, property=85,
                 address=address, offset=address - 1, count=2, kind="S32", decimals=decimals,
                 pointtype=13, min=LOW, max=HIGH, enum="", mask=0)

    def record(phase):
        audit(dict(timestamp=datetime.now(timezone.utc).isoformat(), phase=phase, profile=profile,
                   key=key, before=expected, requested=value))

    def sending(before):
        if before != expected:
            raise ValueError("The controller reading changed")
        record("attempt")

    if profile == "c203_rtu":
        device = {"port": data["device"], "bridge": data["bridge"]}
        with c203_rtu.Reader(device, data["unit_id"]) as bus:
            if bus.read(enabled[4] - 1, 1) != [1]:
                raise ValueError("Circuit disabled")
            actual = c203_rtu.set_point(bus, point, value, expected, sending)["value"]
    else:
        actual = _usb(data, point, enabled, value, expected, sending)
    if actual != value:
        raise OSError("Readback mismatch")
    record("confirmed")
    return actual
