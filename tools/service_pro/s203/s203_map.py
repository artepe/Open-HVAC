"""Generate the S203 16M 3.0.10 point map from Ouman's public Ounet and Modbus RTU exports.

usage: python s203_map.py VENDOR_DIR OUT.json
VENDOR_DIR holds the two files from BASE (not redistributed here).
"""
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = "https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/"
OUNET, RTU = "S203 16MB_Ounet v3.0.10.xml", "S203_16MB_3_0_10_RTU.xml"


# Object names the vendor left in Finnish inside the English texts.
FINNISH = {"Intervallikäyttö": "Interval operation", "Lämmönpudotus": "Temperature drop",
           "Käyttöv. as.arvon poikkeutus": "DHW setpoint offset"}


def _english(text):
    for fi, en in FINNISH.items():
        text = text.replace(fi, en)
    return text


def _lang(e, key, lang="en-GB"):
    return next((l.get(key) for l in e.findall("lang") if l.get("id") == lang), None)


def convert(folder):
    folder = Path(folder)
    raw = {n: (folder / n).read_bytes() for n in (OUNET, RTU)}
    ounet, rtu = (ET.fromstring(raw[n]) for n in (OUNET, RTU))
    for doc in (ounet, rtu):
        if doc.get("version") != "3.0.10" or not doc.get("name", "").startswith("S203"):
            raise ValueError("wrong controller or application version")
    if rtu.get("addressindexstart") != "1":
        raise ValueError("unexpected Modbus address base")
    modbus = {int(p.get("addressindex")): p for p in rtu.iter("point") if p.get("addressindex")}
    parent = {c: p for p in ounet.iter() for c in p}
    points = []
    for p in ounet.iter("point"):
        a = p.attrib
        if not a.get("objectid"):
            continue          # clock and schedule entries: Modbus only
        group = parent[p]
        addr = int(a["addressindex"]) if a.get("addressindex") else None
        r = modbus.get(addr)
        points.append({
            "object": int(a["objectid"]), "property": int(a["propertyid"]),
            "name": _english(_lang(p, "name") or a.get("name")), "name_fi": a.get("name"),
            "parent": _english(_lang(group, "name") or group.get("name")) if group.tag != "group" else "",
            "pointtype": int(a.get("pointtype", -1)), "unit": a.get("unit") or "",
            "min": a.get("min"), "max": a.get("max"), "enum": (_lang(p, "enum") or a.get("enum") or "").rstrip(";"),
            "write_level": a.get("writeacceslevel"),
            "modbus": None if r is None else {"address": addr, "pdu": addr - 1,
                                               "format": r.get("addressformat"),
                                               "scaling": r.get("scaling") or "1"},
        })
    return {"model": "S203 16M", "version": "3.0.10",
            "sources": {BASE + n: hashlib.sha256(raw[n]).hexdigest() for n in (OUNET, RTU)},
            "points": points}


if __name__ == "__main__":
    m = convert(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(m["points"]), "points,", sum(1 for p in m["points"] if p["modbus"]), "with a Modbus register")
