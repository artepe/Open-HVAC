"""Service-facing EH-800 USB tool.

Wraps the OumanUSB serial driver with a guided, all-settings interface that
mirrors the Ouflex tool: discover, measurements, a grouped parameter catalog
(read + write with the device's own range validation), the on-device file
system, display background images (Ouman 'B2' BMP), custom texts (.edt) and a
change journal with undo. The EH-800 is reached over its USB CDC service port
(VID:PID EB03:0920) using the hidden GET/SET PROPERTY interface.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path

from drivers.ouman.eh800 import OumanUSB, TEXT_OK, Unconfirmed, signed_range
import ouman_image

# Measurement row labels (order as the device prints them).
MEAS_NAMES = [
    "L1 calculated supply target", "Measurement 2", "Measurement 3", "Measurement 4", "Measurement 5",
    "Measurement 6", "L1 calculated supply target 2", "Measurement 8", "L1 supply water temperature",
    "Outdoor temperature", "Outdoor temperature adjusted", "Measurement 12", "Measurement 13",
    "Measurement 14", "L1 valve calculated position", "L1 valve position",
    "Measurement 17", "Measurement 18", "Measurement 19", "Measurement 20",
    "Delayed outdoor temperature", "Measurement 22", "Measurement 23", "Measurement 24",
    "Measurement 25", "Measurement 26", "Measurement 27", "Digital input",
]

# Display names the controller lets you change with SET PROPERTY (docs/EH800B_USB_PROTOCOL.md).
# 401/402 (web user name and password) and 405 (web port) are deliberately left out.
TEXT_PROPS = {
    131: "L1 circuit name", 218: "L2 circuit name",
    9: "Measurement name", 10: "Measurement name", 354: "Measurement name", 355: "Measurement name",
    358: "Measurement name", 359: "Measurement name", 360: "Measurement name",
    420: "Bus measurement name", 28: "Alarm name", 383: "Alarm name",
    51: "Settings menu name",
}
IMAGE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,24}\.bmp$")

# Friendly labels for the common service parameters (raw_name -> label).
FRIENDLY = {
    "KOTONA_POISSA_KYTKIN_KAYTOSSA": "Home/away switch in use",
    "KIELI": "Language",
    "L1_HUONEASETUSARVO": "Room temperature setpoint",
    "L1_MENOVEDEN_ASETUSARVO": "Supply water setpoint (fixed)",
    "L1_KOTONA_POISSA_MENOVESI": "Away mode supply water",
    "L1_HUONE_PUDOTUS_1": "Room temperature drop 1",
    "L1_HUONE_PUDOTUS_2": "Room temperature drop 2",
    "L1_VAPAA_PUDOTUS_0": "Free drop (supply water)",
    "L1_VAPAA_PUDOTUS_HUONE": "Free drop (room)",
    "L1_PALUUVEDEN_MINIMIRAJA": "Return water minimum limit",
    "L1_PALUUVEDEN_MAKSIMIRAJA": "Return water maximum limit",
    "L1_MENOVEDEN_MAKS_MUUTOSNOPEUS": "Supply water max. rate of change",
    "L1_MENOVEDEN_MAKS_POIKKEAMA": "Supply water max. deviation",
    "L1_SYYSKUIVAUS_ULKOL_RAJA": "Autumn drying outdoor limit",
    "L1_HUONE_ALARAJAHAL": "Room temperature low alarm",
    "L1_HUONE_YLARAJHAL": "Room temperature high alarm",
    "L1_HUONE_JAATYMISHAL": "Room freeze alarm",
    "L1_VESI_ALARAJAHAL": "Supply water low alarm",
    "L1_PALUUVESI_ALARAJAHAL": "Return water low alarm",
    "VARAAJA_ALARAJAHAL": "Storage tank low alarm",
    "VARAAJA_YLARAJAHAL": "Storage tank high alarm",
    "KATTILA_ALARAJAHAL": "Boiler low alarm",
    "KATTILA_YLARAJAHAL": "Boiler high alarm",
    "AURINKOKERAIN_ALARAJAHAL": "Solar collector low alarm",
    "AURINKOKERAIN_YLARAJAHAL": "Solar collector high alarm",
}

# Plain-language "what does this do" help, keyed by raw_name. Shown under each
# setting so a non-expert understands it before changing it.
EXPLAIN = {
    "KOTONA_POISSA_KYTKIN_KAYTOSSA":
        "Enables Home/Away control. In Away mode the controller lowers the "
        "temperature to save energy.",
    "KIELI": "The controller display language.",
    "L1_HUONEASETUSARVO":
        "Target room temperature. The controller adjusts the supply water so that the room "
        "stays at this temperature. This is the most common comfort adjustment.",
    "L1_MENOVEDEN_ASETUSARVO":
        "Fixed supply water target when control is not based on the outdoor temperature.",
    "L1_KOTONA_POISSA_MENOVESI":
        "Supply water temperature in Away mode. A lower value saves energy while away.",
    "L1_HUONE_PUDOTUS_1":
        "How many degrees the room temperature drops in the first drop period "
        "(for example at night). A larger value saves more and is cooler indoors.",
    "L1_HUONE_PUDOTUS_2":
        "Room temperature drop in the second program period. Works like drop 1.",
    "L1_VAPAA_PUDOTUS_0":
        "Supply water drop under free control (for example external control or calendar).",
    "L1_VAPAA_PUDOTUS_HUONE":
        "Room temperature drop under free control.",
    "L1_PALUUVEDEN_MINIMIRAJA":
        "Lowest allowed return water temperature. Protects the boiler from return water that is too cold.",
    "L1_PALUUVEDEN_MAKSIMIRAJA":
        "Highest allowed return water temperature. Limits heat recovery or the district heating return.",
    "L1_MENOVEDEN_MAKS_MUUTOSNOPEUS":
        "Maximum rise in the supply water target in °C per minute after a temperature reduction.",
    "L2_MENOVEDEN_MAKS_MUUTOSNOPEUS":
        "Maximum rise in the supply water target in °C per minute after a temperature reduction.",
    "L1_KASIAJO_ASENTO":
        "Writing the manual position may cause delayed valve movement even after restoring the old value.",
    "L1_MENOVEDEN_MAKS_POIKKEAMA":
        "Largest allowed deviation from the supply water target before the controller corrects.",
    "L1_SYYSKUIVAUS_ULKOL_RAJA":
        "Outdoor temperature below which autumn drying keeps the heating on to remove "
        "moisture in autumn.",
    "L1_HUONE_ALARAJAHAL":
        "The controller alarms if the room temperature falls below this.",
    "L1_HUONE_YLARAJHAL":
        "The controller alarms if the room temperature rises above this.",
    "L1_HUONE_JAATYMISHAL":
        "Freeze risk alarm limit for the room. Protects the pipework from frost.",
    "L1_VESI_ALARAJAHAL":
        "Supply water low limit alarm. Warns of heating water that is too cold.",
    "L1_PALUUVESI_ALARAJAHAL":
        "Return water low limit alarm.",
    "VARAAJA_ALARAJAHAL": "Storage tank low temperature limit; falling below it raises an alarm.",
    "VARAAJA_YLARAJAHAL": "Storage tank high temperature limit; exceeding it raises an alarm.",
    "KATTILA_ALARAJAHAL": "Boiler low temperature alarm.",
    "KATTILA_YLARAJAHAL": "Boiler high temperature alarm.",
    "AURINKOKERAIN_ALARAJAHAL": "Solar collector low alarm.",
    "AURINKOKERAIN_YLARAJAHAL": "Solar collector high alarm.",
}

# Keyword-based fallback so every parameter gets at least a generic explanation.
EXPLAIN_HINTS = [
    ("ASETUSARVO", "Target value the controller tries to hold."),
    ("PUDOTUS", "How much the temperature drops in a saving period."),
    ("ALARAJAHAL", "Alarm limit: falling below it raises an alarm."),
    ("YLARAJAHAL", "Alarm limit: exceeding it raises an alarm."),
    ("YLARAJHAL", "Alarm limit: exceeding it raises an alarm."),
    ("JAATYMIS", "Freeze protection limit against frost damage."),
    ("MINIMIRAJA", "Lowest allowed value."),
    ("MAKSIMIRAJA", "Highest allowed value."),
    ("MUUTOSNOPEUS", "How fast the value may change over time."),
    ("POIKKEAMA", "Largest allowed difference from the target before correction."),
    ("VIIVE", "Delay before the function starts."),
    ("AIKA", "Time setting (in minutes unless stated otherwise)."),
    ("MENOVE", "Temperature setting for the water going to the heating network."),
    ("PALUUVE", "Temperature setting for the water returning from the heating network."),
    ("HUONE", "Room temperature setting."),
    ("VARAAJA", "Hot water tank setting."),
    ("KATTILA", "Boiler setting."),
    ("AURINKO", "Solar heat setting."),
    ("VENTTIIL", "Control valve command (0–100 %)."),
    ("RELE", "Relay control setting (on/off or operating mode)."),
    ("SMS", "Text message (GSM) setting for remote control."),
    ("PIN", "PIN code for the device lock."),
    ("KIELI", "Display language setting."),
]


def explain_of(raw_name: str) -> str:
    if raw_name in EXPLAIN:
        return EXPLAIN[raw_name]
    n = raw_name.upper()
    for kw, txt in EXPLAIN_HINTS:
        if kw in n:
            return txt
    return ""

# (regex on raw_name, friendly group name). First match wins.
GROUPS = [
    (r"^L1_.*HAL$|^L1_.*JAATYMIS", "Heating L1 – alarm limits"),
    (r"^L1_", "Heating L1"),
    (r"^L2_.*HAL$|^L2_.*JAATYMIS", "Heating L2 – alarm limits"),
    (r"^L2_", "Heating L2"),
    (r"VARAAJA|KATTILA|AURINKO", "Tank / boiler / solar"),
    (r"^HB_", "Cooling / pump (HB)"),
    (r"^RELE", "Relay controls"),
    (r"HAL$|HALYT", "Alarms"),
    (r"SMS|MODEEMI|OPERAATTORI|^PIN|LUKITUS|SANOMA|LAITETUNNUS", "Messages / GSM / lock"),
    (r"MITT|VAYLA", "Measurement and bus settings"),
    (r"VENTTIIL", "Valve control"),
    (r"KESKILAMPO|VUOROKAUDEN|LASKURI|TARKISTETTU|ENSIKAYNN", "Status / counters (read only)"),
]

TEMP_HINTS = ("LAMPOTIL", "LAMPO", "MENOVE", "PALUUVE", "VESI", "HUONE",
              "VARAAJA", "KATTILA", "ULKO", "KERAIN", "ASETUSARVO", "PUDOTUS",
              "JAATYMIS", "NOSTORAJA")


def humanize(raw_name: str) -> str:
    if raw_name in FRIENDLY:
        return FRIENDLY[raw_name]
    s = raw_name.replace("_", " ").lower()
    return s[:1].upper() + s[1:]


def group_of(raw_name: str) -> str:
    for rx, name in GROUPS:
        if re.search(rx, raw_name):
            return name
    return "General settings"


def scale_hint(raw_name: str, mn, mx):
    """Return (scale, unit, decimals) display hint. Raw value * scale = shown."""
    n = raw_name.upper()
    # EH-800/EH-800B 3.1.3 Finnish guide pp. 35, 54 and the observed
    # 600 s interval in the trend export. Prefer exact names to substrings.
    circuit = re.sub(r"^L[12]_", "", n)
    if circuit == "SAATIMEN_P_ALUE":
        return 1.0, "°C", 0
    if circuit in {"SAATIMEN_I_AIKA", "MOOTTORIN_AJOAIKA", "TRENDI_PAIVITYS_JAKSO"}:
        return 1.0, "s", 0
    if circuit == "MENOVEDEN_MAKS_MUUTOSNOPEUS":
        return 0.1, "°C/min", 1
    if circuit == "MP_SUUNNANVAIHTO_VALYS":
        return 0.1, "%", 1
    if circuit == "SAATIMEN_D_AIKA":
        return 1.0, "", 0  # no confirmed time scale for this field
    is_temp = any(k in n for k in TEMP_HINTS)
    if is_temp and mx is not None and mx > 100:
        return 0.1, "°C", 1
    if is_temp:
        return 1.0, "°C", 0
    if "VENTTIIL" in n or "ASENTO" in n or "PWM" in n or "PROSENT" in n:
        return 1.0, "%", 0
    if "MUUTOSNOPEUS" in n:
        return 1.0, "°C/h", 0
    if "VIIVE" in n or "AIKA" in n or "JAKSO" in n:
        return 1.0, "min", 0
    return 1.0, "", 0


INI_RE = re.compile(
    r"^\[(?P<name>[^\]]+)\]//(?P<id>\d+)\s*\n"
    r"value=(?P<value>-?\d*)\s*\n"
    r"(?:min_value=(?P<min>-?\d+)\s*\nmax_value=(?P<max>-?\d+)\s*\n)?",
    re.M,
)


class EH800:
    VID_PID = (0xEB03, 0x0920)

    def __init__(self, data_dir):
        self.dir = Path(data_dir) / "eh800"
        (self.dir / "before").mkdir(parents=True, exist_ok=True)
        (self.dir / "files").mkdir(parents=True, exist_ok=True)
        self.journal = self.dir / "changes.jsonl"
        self.overrides_path = self.dir / "overrides.json"
        self.lock = threading.Lock()

    # ---- per-point user overrides (editable label / Modbus register / note) --
    def _overrides(self):
        try:
            return json.loads(self.overrides_path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_overrides(self, ov):
        self.overrides_path.write_text(
            json.dumps(ov, ensure_ascii=False, indent=2), "utf-8")

    # ---- connection ----------------------------------------------------------
    def _port(self, d):
        from serial.tools.list_ports import comports
        sel = (d or {}).get("port")
        ports = [p.device for p in comports()
                 if (p.vid, p.pid) == self.VID_PID
                 and p.device.startswith("/dev/cu.usbmodem")]
        if sel:
            ports = [p for p in ports if p == sel]
        if not ports:
            raise ValueError("No EH-800 USB device found (EB03:0920). "
                             "Connect the cable and try again.")
        if len(ports) > 1:
            raise ValueError("Several EH-800 devices; choose a port.")
        return ports[0]

    def _dev(self, d):
        return OumanUSB(self._port(d))

    # ---- dispatch ------------------------------------------------------------
    def handle(self, action, d):
        with self.lock:
            fn = getattr(self, "do_" + action.replace("-", "_"), None)
            if fn is None:
                raise ValueError("Unknown EH-800 action")
            return fn(d or {})

    def do_discover(self, d):
        dev = self._dev(d)
        info = dev.info()
        devinfo = info.get("devinfo", "")
        model = serial_no = actuator = ""
        m = re.search(r"Device:\s*(.+?)\s{2,}V?([\d.]+)", devinfo)
        version = ""
        if m:
            model, version = m.group(1).strip(), m.group(2)
        ms = re.search(r"Serial Number:\s*(\S+)", devinfo)
        if ms:
            serial_no = ms.group(1)
        ma = re.search(r"Actuator:\s*(\S+)", devinfo)
        if ma:
            actuator = ma.group(1)
        files = dev.list_files()
        return dict(port=dev.port, model=model, version=version,
                    serial=serial_no, actuator=actuator,
                    os=info.get("osinfo", ""), time=info.get("time", ""),
                    devinfo=devinfo, files_summary=files.get("summary", ""))

    def do_measurements(self, d):
        dev = self._dev(d)
        ov = self._overrides()
        rows = []
        for i, (value, unit) in enumerate(dev.measurements()):
            default = MEAS_NAMES[i] if i < len(MEAS_NAMES) else f"Measurement {i + 1}"
            o = ov.get(f"m{i}", {})
            rows.append(dict(
                index=i, key=f"m{i}",
                label=o.get("label") or default, default_label=default,
                custom_label=bool(o.get("label")),
                modbus=o.get("modbus", ""), note=o.get("note", ""),
                value=value, unit=unit))
        return dict(rows=rows, time=dev.info().get("time", ""))

    # ---- parameter catalog ---------------------------------------------------
    def _parse_catalog(self, dev):
        ini = dev.objects_ini()
        ov = self._overrides()
        items = []
        for m in INI_RE.finditer(ini):
            raw = m.group("name")
            pid = int(m.group("id"))
            vtxt = m.group("value")
            mn = int(m.group("min")) if m.group("min") is not None else None
            mx = int(m.group("max")) if m.group("max") is not None else None
            is_text = vtxt == "" and mn is None
            value = None if vtxt == "" else int(vtxt)
            mn, mx, value = signed_range(mn, mx, value)
            scale, unit, dec = scale_hint(raw, mn, mx)
            writable = (not is_text) and mn is not None and mx is not None and mx > mn
            o = ov.get(str(pid), {})
            default_label = humanize(raw)
            label = o.get("label") or default_label
            items.append(dict(
                id=pid, raw_name=raw,
                label=label, default_label=default_label,
                custom_label=bool(o.get("label")),
                modbus=o.get("modbus", ""), note=o.get("note", ""),
                explain=explain_of(raw),
                group=group_of(raw), value=value, min=mn, max=mx,
                scale=scale, unit=unit, decimals=dec,
                kind="text" if is_text else ("setting" if writable else "status"),
            ))
        return items

    @staticmethod
    def _meta_key(d):
        """Catalog points key on the numeric property id; measurements key on
        'm<index>'. Both live in the same overrides store."""
        if d.get("key"):
            return str(d["key"])
        return str(int(d["id"]))

    def do_set_meta(self, d):
        """Edit a point's display label, Modbus register and note. Safe: these
        are local annotations, nothing is written to the device."""
        pid = self._meta_key(d)
        ov = self._overrides()
        rec = dict(ov.get(pid, {}))
        if "label" in d:
            lab = (d.get("label") or "").strip()
            if lab:
                rec["label"] = lab
            else:
                rec.pop("label", None)
        if "modbus" in d:
            mb = (str(d.get("modbus") or "")).strip()
            rec["modbus"] = mb if mb else ""
        if "note" in d:
            nt = (d.get("note") or "").strip()
            rec["note"] = nt
        rec = {k: v for k, v in rec.items() if v not in ("", None)}
        if rec:
            ov[pid] = rec
        else:
            ov.pop(pid, None)
        self._save_overrides(ov)
        return dict(key=pid, **ov.get(pid, {}))

    def do_reset_meta(self, d):
        pid = self._meta_key(d)
        ov = self._overrides()
        ov.pop(pid, None)
        self._save_overrides(ov)
        return dict(key=pid, reset=True)

    def do_catalog(self, d):
        items = self._parse_catalog(self._dev(d))
        groups = {}
        for it in items:
            groups.setdefault(it["group"], []).append(it)
        order = [g for _, g in GROUPS] + ["General settings"]
        ordered = [dict(group=g, items=groups[g])
                   for g in dict.fromkeys(order) if g in groups]
        for g in groups:
            if g not in {o["group"] for o in ordered}:
                ordered.append(dict(group=g, items=groups[g]))
        return dict(groups=ordered, count=len(items))

    def do_get(self, d):
        return self._dev(d).get_property(int(d["id"]))

    # ---- writes --------------------------------------------------------------
    # Every write goes to the change log twice: before it is sent, with the result "unknown", and
    # again under the same ID when the readback has settled it. A lost connection therefore
    # leaves an entry, and nothing is written if the log cannot be.
    def _record(self, entry):
        entry = dict(entry, id=entry.get("id") or uuid_hex(),
                     at=entry.get("at") or datetime.now().isoformat(timespec="seconds"))
        with open(self.journal, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    @staticmethod
    def _whole(value):
        try:
            number = float(str(value).replace(",", "."))
        except ValueError:
            number = None
        if number is None or not number.is_integer():
            raise ValueError("Enter a whole number.")
        return int(number)

    def _write_property(self, dev, entry):
        """Send entry["written"] once and log it. The readback is the result."""
        entry = self._record(dict(entry, readback=None, result="unknown"))
        try:
            after = dev.set_property(entry["id_prop"], entry["written"])
        except Unconfirmed as exc:
            self._record(dict(entry, error=str(exc)))
            raise
        return self._record(dict(
            entry, name=after["name"], readback=after["value"], min=after["min"], max=after["max"],
            result="ok" if after["value"] == entry["written"] else "mismatch"))

    def do_set(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Allow changes first (test device).")
        value = self._whole(d.get("value"))
        if d.get("expected") is None:
            raise ValueError("Read the current value before changing it.")
        expected = self._whole(d["expected"])
        dev = self._dev(d)
        pid = int(d["id"])
        cur = dev.get_property(pid)
        if cur["min"] is None or cur["max"] is None or cur["max"] <= cur["min"]:
            raise ValueError("This value cannot be changed (no adjustment range).")
        if cur["value"] != expected:
            raise ValueError(f"The value changed on the device (now {cur['value']}, not {expected}). "
                             "Nothing was written.")
        if value < cur["min"] or value > cur["max"]:
            raise ValueError(f"The allowed range is {cur['min']}–{cur['max']}.")
        if value == cur["value"]:
            return dict(kind="property", id_prop=pid, name=cur["name"], label=humanize(cur["name"]),
                        previous=value, written=value, readback=value, result="unchanged")
        entry = dict(kind="property", id_prop=pid, name=cur["name"], label=humanize(cur["name"]),
                     min=cur["min"], max=cur["max"], previous=cur["value"], written=value)
        if not cur["min"] <= cur["value"] <= cur["max"]:
            entry["note"] = "The old value was outside the controller's range, so it cannot be restored."
        return self._write_property(dev, entry)

    def do_undo(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Confirm write access to the test device.")
        target = next((e for e in self.changes() if e["id"] == d.get("undo")), None)
        if target and target.get("kind") == "name":
            return self._undo_name(d, target)
        if target and target.get("kind") == "image":
            return self._undo_image(d, target)
        if not target or target.get("kind") != "property":
            raise ValueError("Change not found.")
        if target.get("previous") is None:
            raise ValueError("The previous value was not saved, so it cannot be restored.")
        dev = self._dev(d)
        pid, previous = int(target["id_prop"]), int(target["previous"])
        cur = dev.get_property(pid)
        self._undoable(target, cur["value"], previous)
        # The controller clamps a SET to its range, so an original outside it cannot come back.
        if cur["min"] is not None and cur["min"] < cur["max"] and not cur["min"] <= previous <= cur["max"]:
            raise ValueError(f"The previous value {previous} is outside the range the controller accepts "
                             f"({cur['min']}–{cur['max']}), so it cannot be restored.")
        return self._write_property(dev, dict(
            kind="property", id_prop=pid, name=cur["name"], label=target.get("label"),
            min=cur["min"], max=cur["max"], previous=cur["value"], written=previous, undo_of=target["id"]))

    @staticmethod
    def _undoable(target, current, previous):
        """Undo only what this change left on the device, never a newer change."""
        if current == previous:
            raise ValueError("The device already has the previous value.")
        left = target.get("readback")
        if current != (target.get("written") if left is None else left):
            raise ValueError(f"The value changed after this write (now {current}). Nothing was restored.")

    def changes(self):
        if not self.journal.exists():
            return []
        out = {}
        for number, line in enumerate(self.journal.read_text("utf-8").splitlines()):
            try:
                entry = json.loads(line)
                out[entry.get("id", number)] = entry  # the settled entry replaces the first one
            except (AttributeError, ValueError):  # a line cut short by a crash
                pass
        return list(out.values())

    def do_changes(self, d):
        rows = []
        for entry in reversed(self.changes()):
            if entry.get("kind") == "property":
                scale, unit, decimals = scale_hint(entry.get("name", ""), entry.get("min"), entry.get("max"))
                entry = dict(entry, scale=scale, unit=unit, decimals=decimals)
            rows.append(entry)
        return dict(changes=rows)

    # ---- files / backgrounds / texts ----------------------------------------
    def do_files(self, d):
        return self._dev(d).list_files()

    def _backup_dir(self):
        folder = self.dir / "images"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def do_download(self, d):
        """Read a file off the device. Images come back decoded, with a PNG preview."""
        name = str(d.get("name") or "")
        raw = self._dev(d).download_from_device(name)
        (self.dir / "files" / name).write_bytes(raw)
        out = dict(name=name, bytes=len(raw))
        if name.lower().endswith(".bmp"):
            try:
                info, grey = ouman_image.decode(raw)
                out.update(width=info["width"], height=info["height"], format=info["format"],
                           levels=info["levels"],
                           image="data:image/png;base64," + base64.b64encode(
                               ouman_image.png(info["width"], info["height"], grey)).decode("ascii"))
            except ouman_image.ImageError as exc:
                out["note"] = str(exc)
        elif name.lower().endswith((".log", ".edt", ".ini", ".txt", ".lng")):
            out["text"] = self._utf8(raw.decode("latin1"))
        return out

    def do_upload(self, d):
        raise ValueError("Writing raw files has been removed. Change images in the Background images section.")

    def _write_image(self, dev, entry, new_bytes):
        """Send the image once and read it back. The pixels read back are the result."""
        name = entry["name"]
        entry = self._record(dict(
            entry, kind="image", id_prop=name, label=f"Image {name}", readback=None, result="unknown",
            sha256=hashlib.sha256(new_bytes).hexdigest(), size=len(new_bytes)))
        try:
            entry["blocks"] = dev.upload_to_device(name, new_bytes).get("blocks")
        except (OSError, RuntimeError) as exc:  # a broken transfer can leave part of the file
            entry["error"] = str(exc)
        try:
            back = dev.download_from_device(name)
        except (OSError, RuntimeError) as exc:
            self._record(dict(entry, error=entry.get("error") or str(exc)))
            raise ValueError(f"{name} was sent, but it could not be read back. Check the display. "
                             "The backup is in the change log.") from exc
        ok = len(back) >= len(new_bytes) and ouman_image.same_pixels(new_bytes, back[:len(new_bytes)])
        return self._record(dict(entry, readback="same" if ok else "different",
                                 result="ok" if ok else "mismatch"))

    def do_image_write(self, d):
        """Replace the pixels of one display image. Header, size and palette stay as they are."""
        if d.get("authorized") is not True:
            raise ValueError("Allow changes first.")
        name = str(d.get("name") or "")
        if not IMAGE_RE.match(name):
            raise ValueError("Invalid image name.")
        if name.lower() == "start.bmp" and d.get("confirm_start") is not True:
            raise ValueError("The start-up image is shown only at start-up. Confirm changing it separately.")
        grey = base64.b64decode(str(d.get("grey") or ""), validate=True)
        dev = self._dev(d)
        listed = {f["name"]: f["size"] for f in dev.list_files().get("files", [])}
        if name not in listed:
            raise ValueError("Image not found on the device.")
        original = dev.download_from_device(name)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self._backup_dir() / f"{stamp}-{name}"
        backup.write_bytes(original)
        new_bytes = ouman_image.encode_like(original, grey)  # refuses a wrong size
        if new_bytes == original:
            return dict(kind="image", name=name, result="unchanged", backup=str(backup))
        return self._write_image(dev, dict(
            name=name, previous=f"{len(original)} B", written=f"{len(new_bytes)} B",
            backup=str(backup)), new_bytes)

    def _undo_image(self, d, target):
        backup = Path(target.get("backup") or "")
        if not backup.is_file() or backup.parent != self._backup_dir():
            raise ValueError("Backup not found.")
        original = backup.read_bytes()
        ouman_image.info(original)
        dev = self._dev(d)
        if target.get("result") == "ok" and target.get("sha256"):
            now = dev.download_from_device(target["name"])[:target["size"]]
            if hashlib.sha256(now).hexdigest() != target["sha256"]:
                raise ValueError("The image changed after this write. Nothing was restored.")
        return self._write_image(dev, dict(
            name=target["name"], previous="changed", written="backup", backup=str(backup),
            undo_of=target["id"]), original)

    @staticmethod
    def _utf8(text):
        """The driver decodes the serial stream as latin1; recover UTF-8 bytes."""
        try:
            return text.encode("latin1", "ignore").decode("utf-8")
        except UnicodeDecodeError:
            return text

    def _text_rows(self, dev, name):
        raw = self._utf8(dev.type_file(name))
        rows = []
        for line in raw.replace("\r", "").split("\n"):
            m = re.match(r"\s*(\d+)\|(.*)$", line)
            if m:
                rows.append(dict(id=int(m.group(1)), text=m.group(2)))
        return rows

    def do_text(self, d):
        """Read a language/custom-text file (.edt) as id|text lines (read only)."""
        name = d.get("name", "suomi.edt")
        return dict(name=name, rows=self._text_rows(self._dev(d), name))

    def do_set_text(self, d):
        raise ValueError("Rewriting the text file has been removed: it left the display texts "
                         "garbled until a restart. Change names in the Names section.")

    # ---- display names (SET PROPERTY, one word) -------------------------------------
    def do_names(self, d):
        dev = self._dev(d)
        rows = []
        for pid, label in TEXT_PROPS.items():
            try:
                t = dev.get_text(pid)
                rows.append(dict(id=pid, label=label, name=t["name"], text=t["text"],
                                 several_words=" " in t["text"].strip()))
            except RuntimeError:
                rows.append(dict(id=pid, label=label, name="", text=None, error="No response"))
        return dict(rows=rows)

    @staticmethod
    def _check_name_store(dev):
        # Even a one-word SET can turn pre-existing XModem padding into
        # extra overrides. Ignore padding *outside* the stored file only.
        listing = dev.list_files()
        files = listing["files"]
        count = re.match(r"(\d+) files", listing.get("summary", ""))
        if not files or (count and int(count[1]) != len(files)):
            raise ValueError("Incomplete file list. Check the display names before editing.")
        for item in files:
            if not item["name"].lower().endswith(".edt") or not item["size"]:
                continue
            data = dev.download_from_device(item["name"])
            size = item["size"]
            if len(data) < size or b"\x1a" in data[:size]:
                raise ValueError("The display name file is incomplete or contains stored transfer padding. "
                                 "A rename could alter unrelated labels. Check the overrides on the controller.")

    def do_rename(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Allow changes first.")
        pid = int(d["id"])
        if pid not in TEXT_PROPS:
            raise ValueError("This name cannot be changed.")
        text = str(d.get("text") or "")
        if not TEXT_OK.match(text):
            raise ValueError("The name must be one word (1–20 characters, no spaces or |).")
        if d.get("expected") is None:
            raise ValueError("Read the current name before changing it.")
        dev = self._dev(d)
        self._check_name_store(dev)
        before = dev.get_text(pid)
        if d["expected"] != before["text"]:
            raise ValueError(f"The name changed on the device (now “{before['text']}”). Read the names again.")
        return self._write_name(dev, dict(id_prop=pid, name=before["name"], label=TEXT_PROPS[pid],
                                          previous=before["text"], written=text))

    def _write_name(self, dev, entry, accept=("ok", None)):
        """Send the name once. `accept` is the result and note when the readback equals it."""
        entry = self._record(dict(entry, kind="name", readback=None, result="unknown"))
        try:
            dev.set_text(entry["id_prop"], entry["written"])
        except (OSError, RuntimeError):
            pass  # reply not understood; the readback decides and the entry stays undoable
        try:
            after = dev.get_text(entry["id_prop"])
        except (OSError, RuntimeError) as exc:
            self._record(dict(entry, error=str(exc)))
            raise ValueError("The name was sent once and could not be read back. Check the display.") from exc
        result, note = accept if after["text"] == entry["written"] else ("mismatch", None)
        if note:
            entry["note"] = note
        return self._record(dict(entry, readback=after["text"], result=result))

    def _undo_name(self, d, target):
        pid = int(target["id_prop"])
        previous = (target.get("previous") or "").strip()
        word = previous.split(" ")[0] if previous else ""
        if not TEXT_OK.match(word):
            raise ValueError("The previous name cannot be written back through this interface.")
        dev = self._dev(d)
        self._check_name_store(dev)
        before = dev.get_text(pid)
        self._undoable(target, before["text"], previous)
        whole = word == previous
        return self._write_name(dev, dict(
            id_prop=pid, name=before["name"], label=target.get("label"), previous=before["text"],
            written=word, undo_of=target["id"]), accept=("ok", None) if whole else (
                "partial", "The original name had several words; the USB interface stores only the first."))


def uuid_hex():
    import uuid
    return uuid.uuid4().hex[:12]
