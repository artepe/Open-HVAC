"""Service Pro view for the Ouflex C / Ouflex S family on USB (C203, S203).

Reads: identity, every mapped point by group, display names, flash file list and display
images (XModem upload, controller -> Mac). Writes: display names only (property 28), each
one explicitly authorized, read back, journaled and undoable. Settings, files, firmware and
images are never written from here.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import ouman_image
from ouman_usb import (ConsoleError, DESCRIPTION, OuflexConsole, check_name, usb_devices)

GROUPS = {
    "io": ("Tulot ja lähdöt", (6, 7, 8, 9, 10, 11)),
    "calc": ("Laskenta ja tilat", (12, 18)),
    "settings": ("Asetukset", (13,)),
    "alarms": ("Hälytykset", (14,)),
    "manual": ("Käsiajot", (5,)),
}
NAMEABLE = (6, 7, 8, 9, 10, 11)
KIND = {6: "Mittaus", 7: "Analogialähtö", 8: "Digitaalitulo", 9: "Rele", 10: "Digitaalitulo",
        11: "Rele", 12: "Laskenta", 13: "Asetus", 14: "Hälytys", 5: "Käsiajo", 18: "Aikaohjelma"}


def _enum(text):
    out = {}
    for part in (text or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                out[int(k.strip())] = v.strip()
            except ValueError:
                pass
    return out


def normalize(raw):
    """C203 (Modbus-derived) and S203 (Ounet-derived) maps -> one list of USB points."""
    points = []
    for p in raw.get("points", []):
        obj = p.get("object", p.get("objectid"))
        prop = p.get("property", p.get("propertyid"))
        if obj is None or prop is None:
            continue  # clock and schedule blocks exist only over Modbus
        if "decimals" in p:
            decimals = int(p.get("decimals") or 0)
        else:
            scaling = str((p.get("modbus") or {}).get("scaling") or "1")
            decimals = max(0, len(scaling) - 1) if scaling.startswith("1") and set(scaling[1:]) <= {"0"} else 1
        points.append(dict(object=int(obj), property=int(prop), name=p.get("name") or "",
                           group=p.get("group") or p.get("parent") or "", unit=p.get("unit") or "",
                           pointtype=int(p.get("pointtype") or 0), enum=_enum(p.get("enum")),
                           decimals=decimals, min=p.get("min"), max=p.get("max")))
    return points


class OuflexC:
    def __init__(self, data_dir, audit=None, maps_dir=None):
        self.dir = Path(data_dir) / "ouflexc"
        (self.dir / "images").mkdir(parents=True, exist_ok=True)
        self.journal = self.dir / "changes.jsonl"
        self.audit = Path(audit) if audit else None
        self.maps_dir = Path(maps_dir) if maps_dir else Path(__file__).with_name("ouflexc_maps")
        self.lock = threading.Lock()
        self.files_seen = {}

    # ---- helpers ------------------------------------------------------------
    def handle(self, action, d):
        with self.lock:
            fn = getattr(self, "do_" + action.replace("-", "_"), None)
            if fn is None:
                raise ValueError("Tuntematon C203/S203-toiminto")
            try:
                return fn(d or {})
            except ConsoleError as exc:
                raise ValueError(str(exc))

    def maps(self):
        out = {}
        for f in sorted(self.maps_dir.glob("*.json")):
            try:
                raw = json.loads(f.read_text("utf-8"))
                out[(str(raw.get("model")), str(raw.get("version")))] = f
            except (OSError, ValueError):
                continue
        return out

    def points_for(self, ident):
        f = self.maps().get((ident["model"], ident["app"]))
        if not f:
            return None
        return normalize(json.loads(f.read_text("utf-8")))

    def console(self, d, write=False):
        return OuflexConsole.open(d.get("port") or None, write=write)

    @staticmethod
    def shown(point, v):
        if v is None:
            return dict(value=None, text="Ei vastausta", error=True)
        if v.get("type") == 10:
            return dict(value=v.get("text", ""), text=v.get("text", ""))
        num = v.get("number")
        if num is None:
            return dict(value=v.get("value"), text=str(v.get("value")))
        if point["enum"] and float(num).is_integer() and int(num) in point["enum"]:
            return dict(value=num, text=point["enum"][int(num)])
        if point["property"] == 662:
            return dict(value=num, text="Aktiivinen" if int(num) & 1 else "Ei aktiivinen")
        text = ("%." + str(point["decimals"]) + "f") % num if point["decimals"] else str(int(round(num)))
        return dict(value=num, text=(text.replace(".", ",") + (" " + point["unit"] if point["unit"] else "")))

    def _record(self, entry):
        entry = dict(id=uuid.uuid4().hex[:12], at=datetime.now().isoformat(timespec="seconds"), **entry)
        with self.journal.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if self.audit:
            with self.audit.open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(source="ouflexc-usb", **entry), ensure_ascii=False) + "\n")
        return entry

    def changes(self):
        if not self.journal.exists():
            return []
        out = []
        for line in self.journal.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    # ---- actions ------------------------------------------------------------
    def do_ports(self, d):
        return dict(ports=usb_devices())

    def do_discover(self, d):
        with self.console(d) as c:
            ident = c.identify()
            port = c.port.port
        points = self.points_for(ident)
        counts = {}
        if points:
            for key, (_, types) in GROUPS.items():
                counts[key] = sum(p["pointtype"] in types for p in points)
            counts["names"] = len({p["object"] for p in points if p["pointtype"] in NAMEABLE})
        return dict(port=port, **ident, mapped=bool(points), counts=counts,
                    maps=[f"{m} {v}" for m, v in self.maps()])

    def do_values(self, d):
        """One chunk of a group (about 0.15 s a point on USB); the page asks for the next one."""
        group = d.get("group") or "io"
        if group not in GROUPS:
            raise ValueError("Tuntematon ryhmä")
        start = max(0, int(d.get("start") or 0))
        limit = min(120, max(1, int(d.get("limit") or 60)))
        title, types = GROUPS[group]
        with self.console(d) as c:
            ident = c.identify()
            points = self.points_for(ident)
            if points is None:
                raise ValueError(f"Tälle versiolle ({ident['model']} {ident['app']}) ei ole pistekarttaa")
            chosen = [p for p in points if p["pointtype"] in types]
            rows, started = [], time.monotonic()
            for p in chosen[start:start + limit]:
                try:
                    v = c.get(p["object"], p["property"])
                except ConsoleError:
                    v = None
                rows.append(dict(object=p["object"], property=p["property"], name=p["name"],
                                 group=p["group"], kind=KIND.get(p["pointtype"], ""), **self.shown(p, v)))
        end = start + len(rows)
        return dict(group=group, title=title, rows=rows, total=len(chosen),
                    next=end if end < len(chosen) else None, seconds=round(time.monotonic() - started, 1))

    def _name_objects(self, points):
        seen, out = set(), []
        for p in points:
            if p["pointtype"] in NAMEABLE and p["object"] not in seen:
                seen.add(p["object"])
                out.append(p)
        return out

    def do_names(self, d):
        with self.console(d) as c:
            ident = c.identify()
            points = self.points_for(ident)
            if points is None:
                raise ValueError(f"Tälle versiolle ({ident['model']} {ident['app']}) ei ole pistekarttaa")
            rows = []
            for p in self._name_objects(points):
                v = c.get(p["object"], DESCRIPTION)
                custom = v.get("text") if v and v.get("type") == 10 else None
                rows.append(dict(object=p["object"], default=p["name"], kind=KIND.get(p["pointtype"], ""),
                                 custom=custom, readable=custom is not None,
                                 size=(v or {}).get("size")))
        return dict(model=ident["model"], app=ident["app"], rows=rows)

    def _write_name(self, d, obj, text, label, expected=None, undo_of=None):
        if d.get("authorized") is not True:
            raise ValueError("Salli muutokset ensin")
        check_name(text)
        with self.console(d, write=True) as c:
            ident = c.identify()
            points = self.points_for(ident)
            allowed = {p["object"]: p for p in self._name_objects(points or [])}
            if obj not in allowed:
                raise ValueError("Tämän kohteen nimeä ei voi muuttaa tästä")
            before = c.get(obj, DESCRIPTION)
            if not before or before.get("type") != 10:
                raise ValueError("Nimeä ei voitu lukea ennen muutosta")
            previous = before["text"]
            if expected is not None and expected != previous:
                raise ValueError("Nimi on muuttunut laitteella (nyt “%s”). Lue nimet uudelleen." % previous)
            entry = dict(kind="name", model=ident["model"], app=ident["app"], object=obj,
                         label=label or allowed[obj]["name"], previous=previous, written=text)
            if undo_of:
                entry["undo_of"] = undo_of
            if previous == text:
                return dict(entry, readback=previous, result="unchanged")
            try:
                readback = c.set_name(obj, text)
            except (ConsoleError, ValueError) as exc:
                try:  # an unclear reply is settled by reading the name back
                    readback = c.name(obj)
                except ConsoleError:
                    readback = None
                if readback is None or readback == previous:
                    return self._record(dict(entry, result="error", error=str(exc), readback=readback))
        result = "ok" if readback == text else "mismatch"
        return self._record(dict(entry, readback=readback, result=result))

    def do_rename(self, d):
        obj = int(d["object"])
        return self._write_name(d, obj, "" if d.get("text") is None else str(d["text"]),
                                d.get("label"), expected=d.get("expected"))

    def do_undo(self, d):
        target = next((e for e in self.changes() if e["id"] == d.get("id")), None)
        if not target or target.get("result") not in ("ok", "mismatch"):
            raise ValueError("Muutosta ei löytynyt tai sitä ei kirjoitettu")
        return self._write_name(d, int(target["object"]), target["previous"], target.get("label"),
                                expected=target.get("readback"), undo_of=target["id"])

    def do_changes(self, d):
        return dict(changes=list(reversed(self.changes()))[:200])

    def do_files(self, d):
        with self.console(d) as c:
            ident = c.identify()
            files = c.dir()
        self.files_seen = {f["name"]: f["size"] for f in files}
        images = [f for f in files if f["name"].lower().endswith(".bmp")]
        return dict(model=ident["model"], files=files, images=images,
                    total=sum(f["size"] for f in files))

    def do_image(self, d):
        name = str(d.get("name") or "")
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}\.bmp", name):
            raise ValueError("Vain kuvatiedostoja (.bmp) voi lukea")
        size = self.files_seen.get(name)
        with self.console(d) as c:
            ident = c.identify()
            data = c.upload(name, size=size)
        folder = self.dir / "images" / re.sub(r"[^A-Za-z0-9_.-]", "_", f"{ident['model']}-{ident['app']}")
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        (folder / f"{stamp}-{name}").write_bytes(data)
        out = dict(name=name, bytes=len(data), saved=str(folder / f"{stamp}-{name}"),
                   data="data:application/octet-stream;base64," + base64.b64encode(data).decode("ascii"))
        try:
            i, grey = ouman_image.decode(data)
            out.update(width=i["width"], height=i["height"], bpp=i["bpp"], format=i["format"],
                       levels=i["levels"],
                       preview="data:image/png;base64," + base64.b64encode(
                           ouman_image.png(i["width"], i["height"], grey)).decode("ascii"))
        except ouman_image.ImageError as exc:
            out["note"] = str(exc)
        return out

    def do_image_export(self, d):
        """Encode an edited picture in the original file's exact format and keep it on this Mac.
        Nothing is sent to the controller."""
        name = str(d.get("name") or "")
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}\.bmp", name):
            raise ValueError("Virheellinen kuvan nimi")
        original = base64.b64decode(str(d.get("original") or "").split(",")[-1], validate=True)
        grey = base64.b64decode(str(d.get("grey") or ""), validate=True)
        data = ouman_image.encode_like(original, grey)
        folder = self.dir / "muokatut"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        if target.exists():
            target.rename(folder / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{name}")
        target.write_bytes(data)
        return dict(name=name, bytes=len(data), saved=str(target))

    def do_reveal(self, d):
        path = Path(str(d.get("path") or "")).resolve()
        if self.dir.resolve() not in path.parents or not path.exists():
            raise ValueError("Tiedostoa ei löytynyt")
        import subprocess
        subprocess.run(["/usr/bin/open", "-R", str(path)], check=False, timeout=10)
        return dict(ok=True)
