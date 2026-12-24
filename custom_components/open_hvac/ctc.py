"""Blocking CTC operations. The registers and the checks are in drivers/ctc_bms.py."""
from __future__ import annotations

import time

from .drivers import ctc_bms
from .profiles import Point

# CTC warns that the memory of the settings wears out. An automation must not write all the time.
CHANGES_A_DAY = 10
changes = {}  # Times of the changes by pump, since Home Assistant started
CLASSES = {"°C": ("temperature", "measurement"), "kW": ("power", "measurement"),
           "kWh": ("energy", "total_increasing"), "A": ("current", "measurement"),
           "h": ("duration", "total_increasing"), "d": ("duration", "measurement"),
           "ppm": ("carbon_dioxide", "measurement")}
DIFFERENCES = ("_adjustment", "_night_room", "_night_flow")  # Degrees up or down


def points(client, data):
    """The readings, alarms and changeable settings that this installation uses."""
    used = [r for r in ctc_bms.in_use(client) if r.home or r.key in ctc_bms.LIMITS]
    if not used:
        raise OSError("The display does not tell which registers are in use")
    writable = data.get("allow_writes") is True
    words = ctc_bms.read(client, {address for r in used for address in
                                  (*r.addresses, *(r.limits if writable else ()))})
    alarms, information = ctc_bms.alarms(client) or (None, None)
    yield Point("alarm", "Alarm", None if alarms is None else bool(alarms), binary=True,
                device_class="problem")
    for key, name, texts in (("alarms", "Alarms", alarms),
                             ("information", "Information", information)):
        yield Point(key, name, None if texts is None else ", ".join(texts)[:255] or "Nothing active")
    for register in used:
        device_class, state_class = CLASSES.get(register.unit, (None, "measurement"))
        if register.key.endswith(DIFFERENCES):
            device_class = "temperature_delta"
        if register.number < 62000 or register.states:
            state_class = None  # A setting or a text has no statistics
        allowed = ctc_bms.span(register, words) if writable else None
        yield Point(
            register.key, register.name, register.value(ctc_bms.decode(register, words)),
            register.unit or None, device_class=device_class, state_class=state_class,
            setting=allowed and ctc_bms.Span(*(number / register.divisor for number in allowed)),
            options=ctc_bms.options(register, allowed) if allowed and register.states else ())


def write(client, data, key, value, expected):
    """Change one setting and return the value that the pump confirms."""
    made = changes.setdefault((data["host"], data["port"], data["unit_id"]), [])

    def sending(register, before, target):
        now = time.monotonic()
        made[:] = [moment for moment in made if now - moment < 24 * 3600]
        if len(made) >= CHANGES_A_DAY:
            raise ctc_bms.Refused(f"{CHANGES_A_DAY} changes have been made in 24 hours. More would "
                                  "wear the memory of the pump. Nothing was written.")
        made.append(now)

    done = ctc_bms.change(client, key, value, expected, sending)
    if done.after != done.sent:
        raise OSError(f"The change was not confirmed ({done.answer})")
    return done.register.value(done.after)
