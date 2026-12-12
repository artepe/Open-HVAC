"""Alarm and schedule decoding for prior OpenHVAC live-blocks captures."""
from datetime import datetime
from .application import xml


def entry(kind, values):
    a, b, c, value = values
    if kind == "16":
        year, month = 2000 + (a >> 8), a & 255
        day, hour = divmod(b, 256)
        minute, selector = divmod(c, 256)
        if selector == 255:
            return None
        if selector > 17:
            raise ValueError("unknown selector")
        return dict(start=datetime(year, month, day, hour, minute).isoformat(),
                    selector=selector, value=value)
    if not a:
        return None
    if a > 127 or b > 23 or c > 59:
        raise ValueError("invalid day mask or time")
    return dict(day_mask=a, hour=b, minute=c, value=value)


def diagnostics(descriptor, sample):
    root = xml(descriptor)
    if root.attrib["name"] != sample["template"]:
        raise ValueError("template mismatch")
    values = {row["address"]: row["raw"] for row in sample["rows"]}
    calendar = {}
    for block in sample["calendar"]:
        if len(block["raw"]) != block["count"]:
            raise ValueError("short block")
        for i, word in enumerate(block["raw"], block["pdu_address"] + 1):
            if i in calendar or type(word) is not int or not 0 <= word <= 65535:
                raise ValueError("invalid calendar data")
            calendar[i] = word
    alarms, schedules = [], []
    for point in root.iter("point"):
        kind = point.get("pointtype")
        if kind not in {"14", "15", "16", "17"}:
            continue
        address = int(point.attrib["addressindex"])
        if kind == "14":
            raw, = values[address]
            if type(raw) is not int or not 0 <= raw <= 65535:
                raise ValueError("invalid alarm word")
            masks = ["mask", "addressackmask", "addressprioritymask", "addressgroupmask"]
            flags = {}
            for key in masks:
                mask = int(point.attrib[key])
                if not 0 < mask <= 65535:
                    raise ValueError("invalid alarm mask")
                flags[key] = (raw & mask) // (mask & -mask)
            alarms.append(dict(address=address, name=point.get("name"), raw=raw, **flags))
        else:
            count = int(point.attrib["pointcount"])
            if count * 4 != int(point.attrib["addressmultiple"]) or count > 256:
                raise ValueError("unknown schedule layout")
            slots = {}
            for i in range(count):
                words = [calendar[address + i * 4 + j] for j in range(4)]
                decoded = entry(kind, words)
                if decoded:
                    slots[i + 1] = decoded
            schedules.append(dict(address=address, name=point.get("name"), slots=slots))
    return dict(timestamp=sample["timestamp"], alarms=alarms, schedules=schedules)
