"""Generate point metadata from the two matching Ouman C203 1.5.4 exports.

Settings (point type 13, numeric with limits) and selections (point type 12, enumerated)
are marked writable. Measurements, outputs, alarms, clock and schedules are not.
"""
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

BASE = "https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/"
FILES = ("C203_1.5.4_RTU.xml", "C203_1.5.4_Ounet_en-GB.xml")
LABELS = {201:"Outdoor temperature",203:"H1 supply water",205:"H1 return water",209:"H2 supply water",
          211:"H2 return water",215:"DHW supply water",217:"DHW circulation water"}


def convert(folder):
    sources = {}
    trees = []
    for name in FILES:
        data = (Path(folder) / name).read_bytes()
        doc = ET.fromstring(data)
        if doc.get("name") != "C203" or doc.get("version") != "1.5.4":
            raise ValueError("Wrong controller / application version")
        trees.append(doc)
        sources[BASE + name] = hashlib.sha256(data).hexdigest()
    rtu, ounet = trees
    if rtu.get("addressindexstart") != "1":
        raise ValueError("Unexpected address base")
    groups = {int(p.get("addressindex")): (g.get("name_en") or g.get("name"),p)
              for g in rtu.iter("group") for p in g.findall("point")}
    points, seen = [], set()
    for x in ounet.iter("point"):
        addr = int(x.get("addressindex"))
        if addr in groups:
            group, r = groups[addr]
            if x.get("addressformat") != r.get("addressformat"):
                raise ValueError(f"Inconsistent address format at {addr}")
        elif 2 <= addr <= 7:
            group, r = "Clock", x
        elif addr >= 10000:
            group, r = "Schedules", x
        else:
            raise ValueError(f"Unmatched point {addr}")
        kind = r.get("addressformat")
        if r.get("pointtype") == "14":
            kind = "U16"
        elif not kind and r.get("addressmultiple") == "120":
            kind = "BLOCK"
        elif kind not in ("S16", "S32", "U16", "U32") or r.get("registertype") != "Holding":
            raise ValueError(f"Unsupported field at {addr}")
        count = 120 if kind=="BLOCK" else 2 if kind.endswith("32") else 1
        words = set(range(addr,addr+count))
        if seen.intersection(words) or r.get("readacceslevel") != "5":
            raise ValueError(f"Invalid point {addr}")
        seen.update(words)
        technical = x.get("technicalname") or x.get("pointid") or r.get("name")
        label = LABELS.get(addr) or x.get("name") or r.get("name_en") or technical
        for stem, prefix in (("HeatingControl1","H1"),("HeatingControl2","H2"),("DHW_Control","DHW")):
            if technical.startswith(stem) and not label.startswith(prefix):
                label = prefix+" · "+label
        # Ounet also names the native object and property behind each register.
        # The COM5 USB service interface reads those directly.
        native = x.get("objectid"), x.get("propertyid")
        if any(native) and not all(v and v.isdigit() for v in native):
            raise ValueError(f"Invalid object reference at {addr}")
        lo, hi = x.get("min") or r.get("min"), x.get("max") or r.get("max")
        ptype = int(x.get("pointtype","-1"))
        enum = x.get("enum") or r.get("enum","")
        writable = kind != "BLOCK" and not int(r.get("mask","0")) and (
            (ptype == 13 and lo is not None and hi is not None) or (ptype == 12 and "=" in enum))
        points.append(dict(address=addr, offset=addr-1, count=count, kind=kind,
                           name=label, technical=technical, group=group, unit=r.get("unit",""),
                           decimals=int(r.get("decimals","0")), enum=x.get("enum") or r.get("enum",""),
                           mask=int(r.get("mask","0")), pointtype=ptype,
                           min=float(lo) if lo is not None else None,
                           max=float(hi) if hi is not None else None,
                           writable=writable,
                           objectid=int(native[0]) if native[0] else None,
                           propertyid=int(native[1]) if native[1] else None))
    if len(groups) != 743 or len(points)!=764 or len(seen)!=2250:
        raise ValueError("Unexpected C203 1.5.4 map size")
    return dict(model="C203",version="1.5.4",sources=sources, points=sorted(points,key=lambda p:p["address"]))


def blocks(points):
    """Contiguous words only. Never split S32, U32 or a four-word timetable entry."""
    batch=[]
    size=0
    for p in points:
        if p["kind"]=="BLOCK":
            if batch:
                yield batch
                batch, size=[],0
            # This controller rejects continuation offsets within a schedule.
            yield [(p["offset"], 120)]
            continue
        if batch and (batch[-1][0]+batch[-1][1]!=p["offset"] or size+p["count"]>32):
            yield batch
            batch,size=[],0
        batch.append((p["offset"],p["count"]))
        size+=p["count"]
    if batch:
        yield batch


if __name__=="__main__":
    import sys
    doc=convert(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")
    print(len(doc["points"]), "points,",len(list(blocks(doc["points"]))),"blocks")
