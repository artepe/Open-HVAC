"""Presentation data shared by private recordings and the live panel."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ouman_native.eh203 import temperature, decode, identify, native_data
from ouman_native.profile import controller_time
from ouman_native.protocol import ProtocolError, Rejected
from ouman_native.serial_client import Client
from .writer import CONTROLS, FIELDS
from ..eh203_capture import blocks_from_records, replay
from ..eh203_analyze import schedule, settings, size, validate

# Limit even internal callers to known measurement / settings reads.
FAST = (18, 20, 24, 26, 25, 45, 51, 49, 50, 2, 15, 42, 21, 23, 27, 33, 34, 41, 40, 58, 59, 28)
SLOW = (12, 13, 14, 16, 65, 66, 4, 5, 6, 7, 8, 9, 10, 11, 44, 47, 17, 43)
ALLOWED = frozenset((1, *FAST, *SLOW))
BASIC = (18, 20, 24, 26, 25, 45, 51, 49, 50, 12, 13, 14, 15, 16)
EXTRA = {21: "l1_room", 23: "l1_return", 27: "t6", 33: "t9", 34: "t10", 41: "t11"}
TREND = ("outdoor", "l1_supply", "l2_supply", "dhw_supply", "dhw_return",
         "dhw_valve_command", "l1_room", "l1_return", "t6", "t9", "t10", "t11")


def checked(frame, address):
    if address not in ALLOWED:
        raise ProtocolError("Unexpected panel ID")
    data = native_data(frame, address)
    if len(data) != size(address):
        raise ProtocolError(f"Invalid size for ID {address}")
    return data


def sample(port, previous=None, progress=lambda *_: None):
    """Read one coherent batch. Reuse slow blocks only for the same controller."""
    with Client(port, gap=0.5, strict=True, response_decoder=checked) as client:
        identity = client.read(1)
        device = identify(identity)
        cache = previous if previous and previous[1] == identity else {}
        data = {address: cache[address] for address in SLOW if address in cache}
        data[1] = identity
        plan = list(FAST if cache else FAST + SLOW)
        if identity[8] < 200:
            plan = list(BASIC)
        for idx, addr in enumerate(plan, 1):
            progress(device, idx, len(plan))
            try:
                data[addr] = client.read(addr)
            except Rejected:
                if addr not in BASIC:
                    continue
                raise
            if addr == 2:
                at_clock = datetime.now().astimezone()
        if client.read(1) != identity:
            raise ProtocolError("Device changed")
        return data, at_clock if 2 in data else None, client.diagnostics()


def describe(data, when, clock_read=None):
    points = {k: asdict(p) for k, p in decode(data).items() if not k.endswith("_fault")}
    for addr, key in EXTRA.items():
        if addr in data:
            value, quality = temperature(int.from_bytes(data[addr], "big"), True)
            points[key] = dict(value=value, unit="°C", quality=quality)
    clock = drift = None
    if 2 in data:
        try:
            clock = controller_time(data[2])
        except ProtocolError:
            pass
        if clock and clock_read:
            wall = clock_read.astimezone().replace(tzinfo=None)
            drift = round((datetime.fromisoformat(clock) - wall).total_seconds())
    programs = list(schedule(data)) if all(k in data for k in range(4, 10)) else None
    if programs:
        # A deleted heating event may retain only its unused minute.
        programs = [e for e in programs if e["code"] or e["weekday_mask"] or e["pair"][0] >= 8]
    fields = []
    # All available fields, including those on older versions with no curve IDs.
    for field in settings(data, skip_missing=True):
        fields.append({k: field[k] for k in ("key", "value", "unit", "id", "offset", "raw")})
    controls = []
    for key in CONTROLS:
        control = FIELDS[key]
        if control.id in data:
            block = data[control.id]
            raw_value = block[control.offset:control.offset+1]
            controls.append(dict(key=key, id=control.id, offset=control.offset, unit="enum",
                                 value=str(control.decode(raw_value)), raw=raw_value.hex(),
                                 timer=block[3] if control.id in (58, 59) else None))
    routes = {}
    if 17 in data:
        for index, key in ((1, "outdoor"), (3, "l1_room"), (8, "l2_room")):
            routes[key] = data[17][index] == 11
        if routes["l2_room"] and 28 in data:
            value, quality = temperature(int.from_bytes(data[28], "big"), True)
            points["l2_room_bus"] = dict(value=value, unit="°C", quality=quality)
    modes = None
    if 42 in data:
        a, b = data[42]
        modes = [b & 15, b >> 4, a & 15]
    # Do not expose identity bytes, address book, network or alarm content.
    raw = {k: data[k].hex(" ").upper() for k in sorted(ALLOWED - {1}) if k in data}
    return dict(time=when.isoformat(), device=identify(data[1]), points=points,
                clock=clock, drift=drift, weekday=data[40][0] if 40 in data else None,
                rollover=2 in data and data[2][-1] == 60, routes=routes, controls=controls,
                programs=programs, modes=modes, fields=fields, raw=raw)


def trend_row(view):
    return {"time": view["time"], **{k: view["points"].get(k, {}).get("value") for k in TREND}}


def archive(paths: list[Path]):
    if not paths:
        return None
    readings = []
    identity = None
    for path in paths:
        records = replay(path)
        data = blocks_from_records(records)
        validate(data)
        if identity is not None and data[1] != identity:
            raise ProtocolError("Recordings belong to different devices")
        identity = data[1]
        times = {r["id"]: datetime.fromisoformat(r["end"]) for r in records}
        readings.append(describe(data, max(times.values()), times[2]))
    readings.sort(key=lambda result: result["time"])
    return dict(view=readings[-1], history=[trend_row(view) for view in readings])


def demo():
    """Generate an offline preview from synthetic frames. No serial client."""
    return demo_blocks()[0]


def demo_blocks():
    """Demo preview plus the synthetic blocks and clock stamp behind it."""
    import json
    from datetime import timedelta, timezone

    fixture = json.loads(Path(__file__).with_name("simulated.json").read_text())
    data = {addr: bytes(size(addr)) for addr in ALLOWED}
    for item in fixture["frames"]:
        address = item["id"]
        data[address] = checked(bytes.fromhex(item["rx"]), address)
    for k, limits in ((12, [18, 58, 2]), (14, [16, 49, 1])):
        data[k] = data[k][:3] + bytes(limits) + data[k][6:]
    # Synthetic 2.16 profile. Mirror the shared curve mode and signal offsets.
    data[1] = data[1][:8] + bytes([216]) + b"Sep 16 10" + data[1][18:]
    data[66] = bytes([0]) + data[66][1:]
    data[40] = bytes([4])
    initial = dict(signal_max=100, room_delay=.5, pressure_range=8, pressure_upper_alarm=2.2,
                   pressure_filling_alarm=.7, pressure_lower_alarm=.5, pump_summer_threshold=22,
                   l1_room_gain=4, l1_return_min_0=5, l1_return_min_minus20=15, l1_return_max=70,
                   dhw_high_alarm=70, dhw_alarm_delay=600, dhw_feedforward=140, dhw_fast_drive=60,
                   dhw_p_band=70, dhw_i_time=18, dhw_deviation_alarm=25, deviation_alarm_delay=60,
                   power_limit=999, r1_burner_threshold=70, r2_heater_threshold=50,
                   r1_burner_hysteresis=5, r2_heater_hysteresis=5, r1_temperature_threshold=55)
    for c in ("l1", "l2"):
        for suffix, value in dict(p_band=140, i_time=50, actuator_time=150, mv_min_0=10,
                                  mv_min_minus20=30, deviation_alarm=25).items():
            initial[c + "_" + suffix] = value
    for key, value in initial.items():
        field = FIELDS[key]
        block = data[field.id]
        data[field.id] = block[:field.offset] + field.encode(value) + block[field.offset + field.width:]
    data[14] = data[14][:11] + data[12][15:17] + data[14][13:16] + data[12][20:21] + data[14][17:]
    data[15] = bytes([42]) + data[15][1:15] + bytes([35]) + data[15][16:]
    data[4] = bytes.fromhex("00 05 28 01 68") + bytes(26)
    data[5] = bytes([127, 127]) + bytes(12) + bytes([16, 32]) + bytes(15)
    data[21] = (2130).to_bytes(2, "big")
    data[23] = (2980).to_bytes(2, "big")
    data[41] = (3260).to_bytes(2, "big")
    history = []
    for minute, supply in enumerate((3460, 3470, 3500, 3520, 3510, 3540, 3550)):
        stamp = datetime(2026, 1, 15, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)
        data[20] = supply.to_bytes(2, "big")
        local = stamp.astimezone()
        data[2] = local.year.to_bytes(2, "big") + bytes(local.timetuple()[1:6])
        view = describe(data, stamp, stamp)
        history.append(trend_row(view))
    return dict(view=view, history=history), data, stamp
