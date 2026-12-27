"""One JSON request per isolated Studio worker. No server and no write operations.

Live reads: Modbus TCP, Ouflex RPC (network), Ouflex C family on USB (C203, S203) and
EH-800 / EH-800B on USB. Every request is validated in full before any port is opened."""
import base64
import csv
import io
import ipaddress
import json
import math
import struct
import sys
import time
from pathlib import Path

if __package__:
    from custom_components.ouman_ouflex.modbus import Client, ModbusError
    from tools.outool import ek1
    from docs.ouman.ouflex.offline.summarize import summarize
    sys.path.append(str(Path(__file__).resolve().parent / "service"))
else:
    # The app packages exactly these three Open-HVAC helpers beside this script.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ek1
    from modbus import Client, ModbusError
    from summarize import summarize
    # Device drivers live in the app's service folder; Studio's own modules come first.
    sys.path.append(str(Path(__file__).resolve().parent.parent / "Service"))

SOURCES = ("modbus", "ouflex", "ouflexc", "eh800")
EH800_SECRET = (401, 402, 405)  # web user name, password and port: never read from Studio


def connections(data):
    stream = io.StringIO(data.decode("utf-8-sig"), newline="")
    counts = summarize(stream)
    if not 1 <= counts["connections"] <= 15000 or counts["blocks"] > 1500:
        raise ValueError("CSV: expected 1–15,000 rows and at most 1,500 blocks.")
    stream.seek(0)
    rows = csv.reader(stream, strict=True)
    next(rows)
    pins = []
    for row in rows:
        if not row:
            continue
        app, period, block, port, kind, obj, prop, index, name = row
        if any(len(s) > 512 for s in row) or any(int(v) > 0xffffffff for v in (obj, prop, index)):
            raise ValueError(f"CSV: field or ID too long on line {rows.line_num}.")
        pins.append(dict(application=app, period=period, block=block, port=port,
                         type=kind, object=int(obj), property=int(prop), index=int(index), name=name))
    return pins


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected a whole number from {low} to {high}.")
    return value


def address(request):
    host = ipaddress.ip_address(str(request.get("host") or ""))
    if host.is_multicast or host.is_unspecified or str(host) == "255.255.255.255":
        raise ValueError("Enter the IP address of a single device.")
    return host


def divisor(point):
    scale = point["divisor"]
    if type(scale) not in (int, float) or not 0 < scale <= 1e9:
        raise ValueError("Check the divisor.")
    return scale


def plan(request):
    """Validate the whole request and group the reads per connection. Opens nothing."""
    points = request["points"]
    if not isinstance(points, list) or not 1 <= len(points) <= 64:
        raise ValueError("Define 1–64 monitoring points.")
    seen = set()
    jobs = {s: {} if s == "modbus" else [] for s in SOURCES}
    for point in points:
        key = point["id"]
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("Invalid or repeated point ID.")
        seen.add(key)
        source = point.get("source") or "modbus"
        if source not in SOURCES:
            raise ValueError("Unknown connection method.")
        if source == "modbus":
            fc = integer(point["function"], 1, 4)
            offset = integer(point["address"], 0, 65535)
            fmt, scale = point["format"], point["divisor"]
            if fmt not in ("u16", "i16", "ek1", "u32", "i32") or type(scale) not in (int, float) or not 0 < scale <= 1e9:
                raise ValueError("Check the data type and divisor.")
            if (fc < 3 and fmt != "u16") or ((fc < 3 or fmt == "ek1") and scale != 1):
                raise ValueError("Bits and EK1 alarm words are read without scaling.")
            count = 2 if fmt.endswith("32") else 1
            if offset + count > 65536:
                raise ValueError("The 32-bit point exceeds the address range.")
            jobs["modbus"].setdefault((fc, offset, count), []).append((key, fmt, scale))
        elif source == "ouflex":
            obj = integer(point.get("object"), 0, 0xFFFFFFFF)
            prop = integer(point.get("property", 85), 0, 0xFFFFFFFF)
            jobs["ouflex"].append((key, obj, prop, divisor(point)))
        elif source == "ouflexc":
            obj = integer(point.get("object"), 1, 65535)
            prop = integer(point.get("property", 85), 1, 65535)
            jobs["ouflexc"].append((key, obj, prop, divisor(point)))
        else:
            prop = point.get("property")
            if prop is None:
                jobs["eh800"].append((key, "m", integer(point["address"], 0, 63), divisor(point)))
            else:
                prop = integer(prop, 1, 1023)
                if prop in EH800_SECRET:
                    raise ValueError("Studio does not read this EH-800 parameter.")
                jobs["eh800"].append((key, "p", prop, divisor(point)))
    host = address(request) if jobs["modbus"] or jobs["ouflex"] else None
    if jobs["modbus"]:
        port = integer(request["port"], 1, 65535)
        unit = integer(request["unit"], 1, 255)
        jobs["modbus_target"] = (host, port, unit)
    jobs["host"] = host
    return jobs


def finite(value, scale):
    if isinstance(value, bool):
        value = int(value)
    if not isinstance(value, (int, float)):
        raise ValueError("The value is not a number")
    value = value / scale
    if not math.isfinite(value):
        raise ValueError("Invalid measurement range")
    return value


def read_modbus(target, groups, values, failures):
    host, port, unit = target
    deadline = time.monotonic() + 2.5
    client = Client(str(host), port=port, unit=unit)
    for (fc, offset, count), entries in groups.items():
        client.timeout = min(1.0, deadline - time.monotonic())
        try:
            if client.timeout <= 0:
                raise TimeoutError("Sample period exceeded")
            read = client.read_bits if fc <= 2 else client.read
            words = read(offset, count=count, function=fc)
            if len(words) != count:
                raise ValueError("Incomplete Modbus response")
            word = int(words[0]) if count == 1 else (words[0] << 16) | words[1]
            for key, fmt, scale in entries:
                if fmt == "ek1":
                    alarm = ek1.alarm(word)
                    values[key] = dict(value=int(alarm.active), priority=alarm.priority, group=alarm.group)
                else:
                    modulus = 1 << (16 * count)
                    signed = word - modulus if fmt.startswith("i") and word >= modulus // 2 else word
                    value = signed / scale
                    if not math.isfinite(value):
                        raise ValueError("Invalid measurement range")
                    values[key] = dict(value=value)
        except (OSError, ValueError, ModbusError) as exc:
            for key, _, _ in entries:
                values.pop(key, None)
                failures[key] = str(exc) or "Read failed"


def read_ouflex(host, entries, values, failures):
    """Ouflex RPC: portmapper, then PLATFORM proc 4 (property read) for each point."""
    if __package__:
        from tools.outool.rpc import Client as Rpc
    else:
        from outool.rpc import Client as Rpc
    client = Rpc(str(host), timeout=1.5)
    deadline = time.monotonic() + 2.5 + 0.1 * len(entries)
    for key, obj, prop, scale in entries:
        try:
            if time.monotonic() > deadline:
                raise TimeoutError("Sample period exceeded")
            _, value = client.read(obj, prop)
            values[key] = dict(value=finite(value, scale))
        except (OSError, EOFError, ValueError, LookupError, struct.error) as exc:
            failures[key] = str(exc) or "Read failed"


def read_ouflexc(entries, values, failures):
    """C203 / S203 USB console, GETVALUESTRUCT only (the console's read allow-list)."""
    from ouman_usb import ConsoleError, OuflexConsole
    try:
        with OuflexConsole.open(None, write=False) as console:
            if console.getvalue(1, 31) != "OuflexC":
                raise ConsoleError("The USB device did not answer like a C203/S203")
            for key, obj, prop, scale in entries:
                try:
                    v = console.get(obj, prop)
                    if v is None or v.get("number") is None:
                        raise ValueError("No numeric value")
                    values[key] = dict(value=finite(v["number"], scale))
                except (ConsoleError, ValueError) as exc:
                    failures[key] = str(exc) or "Read failed"
    except (ConsoleError, OSError, ImportError) as exc:
        for key, *_ in entries:
            values.pop(key, None)
            failures[key] = str(exc) or "USB connection failed"


def read_eh800(entries, values, failures):
    """EH-800 / EH-800B USB: MEASUREMENTS and GET PROPERTY only."""
    from ouman_usb import usb_devices
    try:
        ports = [d["device"] for d in usb_devices() if d["kind"] == "eh800"]
        if len(ports) != 1:
            raise OSError("No EH-800 on USB" if not ports else "Several EH-800 devices on USB")
        from drivers.ouman.eh800 import OumanUSB
        device = OumanUSB(ports[0])
        rows = device.measurements() if any(kind == "m" for _, kind, _, _ in entries) else []
        for key, kind, ref, scale in entries:
            try:
                if kind == "m":
                    if ref >= len(rows):
                        raise ValueError("No such measurement")
                    values[key] = dict(value=finite(rows[ref][0], scale))
                else:
                    values[key] = dict(value=finite(device.get_property(ref)["value"], scale))
            except (RuntimeError, ValueError, OSError) as exc:
                failures[key] = str(exc) or "Read failed"
    except (RuntimeError, OSError, ImportError) as exc:
        for key, *_ in entries:
            values.pop(key, None)
            failures[key] = str(exc) or "USB connection failed"


def poll(request):
    jobs = plan(request)
    values, failures = {}, {}
    if jobs["modbus"]:
        read_modbus(jobs["modbus_target"], jobs["modbus"], values, failures)
    if jobs["ouflex"]:
        read_ouflex(jobs["host"], jobs["ouflex"], values, failures)
    if jobs["ouflexc"]:
        read_ouflexc(jobs["ouflexc"], values, failures)
    if jobs["eh800"]:
        read_eh800(jobs["eh800"], values, failures)
    return dict(values=values, failures=failures)


def dispatch(request):
    operation = request["operation"]
    if operation == "poll":
        return poll(request)
    if operation in ("connections", "messages"):
        data = base64.b64decode(request["data"], validate=True)
        if len(data) > 4 * 1024 * 1024:
            raise ValueError("The file can be at most 4 MB.")
        if operation == "connections":
            return connections(data)
        return [s._asdict() for s in ek1.messages(data)]
    raise ValueError("Unknown action.")


if __name__ == "__main__":
    try:
        result = dispatch(json.loads(sys.stdin.buffer.read(6 * 1024 * 1024)))
        print(json.dumps({"result": result}, allow_nan=False))
    except (ValueError, KeyError, TypeError, csv.Error, OverflowError) as error:
        print(json.dumps({"error": str(error)}))
