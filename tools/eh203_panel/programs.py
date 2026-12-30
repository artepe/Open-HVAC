"""Bounded 2.16 clock and night setback operations. No arbitrary block requests."""
from __future__ import annotations

from datetime import datetime

from ouman_native.protocol import ProtocolError
from .writer import WriteRefused

ACTIONS = ("sync_clock", "l1_week", "l2_week")
BANKS = (4, 5, 6, 7)


def night_plan(blocks, key, value):
    """Edit a complete on/off pair. Never repurpose a DHW or unknown event."""
    if key not in ACTIONS[1:] or not isinstance(value, dict):
        raise WriteRefused("Invalid schedule")
    channel = int(key[1]) - 1
    on, off = 16 + channel, 32 + channel
    found = []
    spare = None
    for bank in (4, 6):
        events = blocks[bank + 1]
        free = []
        for j in range(14):
            days, code = events[j], events[14 + j]
            if code in (on, off):
                found.append((bank, code, j))
            elif not days and not code:
                free.append(j)
        if spare is None and len(free) >= 2:
            spare = bank, free[0], free[1]
    if found:
        if (len(found) != 2 or found[0][0] != found[1][0]
                or {r[1] for r in found} != {on, off}):
            raise WriteRefused("Complex schedule is read only")
        (bank, _, i), (_, _, j) = sorted(found)
    elif spare:
        bank, i, j = spare
    else:
        raise WriteRefused("No free schedule pair")
    times = bytearray(blocks[bank])
    events = bytearray(blocks[bank + 1])
    a, b = 1 + 2*i, 1 + 2*j

    def summary():
        if not events[i] and not events[j]:
            return "Ei ohjelmaa"
        x, y = (int.from_bytes(times[z:z+2], "big") for z in (a, b))
        names = " ".join(d for n, d in enumerate("ma ti ke to pe la su".split()) if events[i] & (1 << n))
        return f"{names} {x//60:02}:{x%60:02}–{y//60:02}:{y%60:02}"

    if found:
        x, y = (int.from_bytes(times[z:z+2], "big") for z in (a, b))
        end_days = ((events[i] << 1) & 127) | (events[i] >> 6) if y < x else events[i]
        if not (x < 1440 and y < 1440 and x != y and 1 <= events[i] <= 127 and events[j] == end_days):
            raise WriteRefused("Complex schedule is read only")
    old = summary()
    if value.get("remove") is True:
        if not found:
            raise WriteRefused("No schedule to remove")
        events[i] = events[j] = events[i+14] = events[j+14] = 0
        # The dormant minutes can be reused. Do not send an unnecessary second write.
    else:
        start, stop, mask = (value.get(k) for k in ("start", "stop", "days"))
        if (not all(type(t) is int for t in (start, stop, mask))
                or not (0 <= start < 1440 and 0 <= stop < 1440 and start != stop and 1 <= mask <= 127)):
            raise WriteRefused("Invalid schedule")
        times[a:a+2], times[b:b+2] = start.to_bytes(2, "big"), stop.to_bytes(2, "big")
        events[i] = mask
        events[j] = ((mask << 1) & 127) | (mask >> 6) if stop < start else mask
        events[i+14], events[j+14] = on, off
    changes = {addr: bytes(buf) for addr, buf in ((bank, times), (bank+1, events)) if blocks[addr] != buf}
    if not changes:
        raise WriteRefused("The controller already has this value")
    if found and len(changes) > 1:
        raise WriteRefused("Edit schedule times and days separately")
    return old, summary(), changes


def write_action(client, identity, key, value, expected, *, now=lambda: datetime.now().astimezone()):
    """All parameters from the browser are typed. The clock uses local computer time only."""
    if key not in ACTIONS or identity[8] != 216 or client.read(1) != identity:
        raise WriteRefused("This setting is not writable")
    clock = key == "sync_clock"
    plan = (40, 2) if clock else BANKS
    before = {addr: client.read(addr) for addr in plan}
    for addr in plan:
        again = client.read(addr)
        if (before[addr][:-1] != again[:-1] if addr == 2 else before[addr] != again):
            raise WriteRefused("The block changed between two reads")
    observed = (before[40]+before[2][:-1]) if clock else b"".join(before[k] for k in BANKS)
    if observed.hex() != expected:
        raise WriteRefused("The controller value changed since it was displayed")
    if clock:
        instant = now()
        if not 2000 <= instant.year <= 2099 or (instant.hour, instant.minute) == (23, 59):
            raise WriteRefused("Check computer time or wait for midnight")
        day = bytes([instant.isoweekday() % 7])
        changes = {40: day} if before[40] != day else {}
        changes[2] = instant.year.to_bytes(2, "big") + bytes(instant.timetuple()[1:6])
        old = f"{int.from_bytes(before[2][:2], 'big'):04}-" + "%02d-%02d %02d:%02d:%02d" % tuple(before[2][2:])
        new = instant.strftime("%Y-%m-%d %H:%M:%S")
    else:
        old, new, changes = night_plan(before, key, value)
    steps = []
    result, error = "verified", None
    state = dict(before)
    try:
        for addr, payload in changes.items():
            # When adding an event, times are staged in inactive slots first. If anything
            # changed meanwhile, stop before enabling it. Set the weekday before ID 2.
            if steps and (client.read(1) != identity or any(client.read(k) != state[k] for k in plan if k != 2)):
                result = "mismatch"
                break
            step = dict(id=addr, before=before[addr].hex(), requested=payload.hex(), acknowledged=False)
            steps.append(step)
            try:
                client.write(addr, payload)
                step["acknowledged"] = True
            except (OSError, ProtocolError) as exc:
                step["error"] = str(exc)
            x, y = client.read(addr), client.read(addr)
            step["after"] = [x.hex(), y.hex()]
            if addr == 2:
                # The actual seconds can take until the next minute to settle.
                result = "pending" if step["acknowledged"] and x[:5] == y[:5] == payload[:5] else "unknown"
            elif x != payload or y != payload:
                result = "mismatch"
                break
            state[addr] = payload
        if client.read(1) != identity or any(client.read(k) != state[k] for k in plan if k != 2):
            result = "mismatch"
    except (OSError, ProtocolError) as exc:
        result, error = "unknown", str(exc)
    return dict(time=now().isoformat(timespec="seconds"), key=key, old=old, new=new, steps=steps,
                result=result, error=error, action=True, unit="", after=None)
