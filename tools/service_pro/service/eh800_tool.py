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
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from drivers.ouman.eh800 import OumanUSB, TEXT_OK
import ouman_image

# Measurement row labels (order as the device prints them), Finnish.
MEAS_NAMES = [
    "L1 laskettu menovesi", "Mittaus 2", "Mittaus 3", "Mittaus 4", "Mittaus 5",
    "Mittaus 6", "L1 laskettu menovesi 2", "Mittaus 8", "L1 menovesi",
    "Ulkolämpötila", "Ulkolämpötila (suodatettu)", "Mittaus 12", "Mittaus 13",
    "Mittaus 14", "L1 venttiilin laskettu asento", "L1 venttiilin asento",
    "Mittaus 17", "Mittaus 18", "Mittaus 19", "Mittaus 20",
    "Viivästetty ulkolämpötila", "Mittaus 22", "Mittaus 23", "Mittaus 24",
    "Mittaus 25", "Mittaus 26", "Mittaus 27", "Digitaalitulo",
]

# Display names the controller lets you change with SET PROPERTY (docs/EH800B_USB_PROTOCOL.md).
# 401/402 (web user name and password) and 405 (web port) are deliberately left out.
TEXT_PROPS = {
    131: "L1-piirin nimi", 218: "L2-piirin nimi",
    9: "Mittauksen nimi", 10: "Mittauksen nimi", 354: "Mittauksen nimi", 355: "Mittauksen nimi",
    358: "Mittauksen nimi", 359: "Mittauksen nimi", 360: "Mittauksen nimi",
    420: "Väylämittauksen nimi", 28: "Hälytyksen nimi", 383: "Hälytyksen nimi",
    51: "Asetusvalikon nimi",
}
IMAGE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,24}\.bmp$")

# Friendly labels for the common service parameters (raw_name -> Finnish label).
FRIENDLY = {
    "KOTONA_POISSA_KYTKIN_KAYTOSSA": "Kotona/poissa-kytkin käytössä",
    "KIELI": "Kieli",
    "L1_HUONEASETUSARVO": "Huonelämpötilan asetusarvo",
    "L1_MENOVEDEN_ASETUSARVO": "Menoveden asetusarvo (kiinteä)",
    "L1_KOTONA_POISSA_MENOVESI": "Poissa-tilan menovesi",
    "L1_HUONE_PUDOTUS_1": "Huonelämpötilan pudotus 1",
    "L1_HUONE_PUDOTUS_2": "Huonelämpötilan pudotus 2",
    "L1_VAPAA_PUDOTUS_0": "Vapaa pudotus (menovesi)",
    "L1_VAPAA_PUDOTUS_HUONE": "Vapaa pudotus (huone)",
    "L1_PALUUVEDEN_MINIMIRAJA": "Paluuveden minimiraja",
    "L1_PALUUVEDEN_MAKSIMIRAJA": "Paluuveden maksimiraja",
    "L1_MENOVEDEN_MAKS_MUUTOSNOPEUS": "Menoveden maks. muutosnopeus",
    "L1_MENOVEDEN_MAKS_POIKKEAMA": "Menoveden maks. poikkeama",
    "L1_SYYSKUIVAUS_ULKOL_RAJA": "Syyskuivauksen ulkolämpöraja",
    "L1_HUONE_ALARAJAHAL": "Huonelämpötilan alarajahälytys",
    "L1_HUONE_YLARAJHAL": "Huonelämpötilan ylärajahälytys",
    "L1_HUONE_JAATYMISHAL": "Huoneen jäätymishälytys",
    "L1_VESI_ALARAJAHAL": "Menoveden alarajahälytys",
    "L1_PALUUVESI_ALARAJAHAL": "Paluuveden alarajahälytys",
    "VARAAJA_ALARAJAHAL": "Varaajan alarajahälytys",
    "VARAAJA_YLARAJAHAL": "Varaajan ylärajahälytys",
    "KATTILA_ALARAJAHAL": "Kattilan alarajahälytys",
    "KATTILA_YLARAJAHAL": "Kattilan ylärajahälytys",
    "AURINKOKERAIN_ALARAJAHAL": "Aurinkokeräimen alarajahälytys",
    "AURINKOKERAIN_YLARAJAHAL": "Aurinkokeräimen ylärajahälytys",
}

# Plain-language "what does this do" help, keyed by raw_name. Shown under each
# setting so a non-expert understands it before changing it.
EXPLAIN = {
    "KOTONA_POISSA_KYTKIN_KAYTOSSA":
        "Ottaa käyttöön Kotona/Poissa-ohjauksen. Poissa-tilassa säädin pudottaa "
        "lämpötilaa energian säästämiseksi.",
    "KIELI": "Säätimen näytön kieli.",
    "L1_HUONEASETUSARVO":
        "Huoneen tavoitelämpötila. Säädin ohjaa menovettä niin, että huone pysyy "
        "tässä lämpötilassa. Tämä on yleisin säätö mukavuuden hakemiseen.",
    "L1_MENOVEDEN_ASETUSARVO":
        "Kiinteä menoveden tavoitelämpötila silloin kun säätö ei perustu ulkolämpötilaan.",
    "L1_KOTONA_POISSA_MENOVESI":
        "Menoveden lämpötila Poissa-tilassa. Pienempi arvo säästää energiaa poissa ollessa.",
    "L1_HUONE_PUDOTUS_1":
        "Kuinka monta astetta huonelämpötilaa lasketaan 1. pudotusjaksolla "
        "(esim. yöpudotus). Suurempi arvo = enemmän säästöä, viileämpi sisällä.",
    "L1_HUONE_PUDOTUS_2":
        "Huonelämpötilan pudotus 2. ohjelmajaksolla. Toimii kuten pudotus 1.",
    "L1_VAPAA_PUDOTUS_0":
        "Menoveden pudotus vapaasti ohjattuna (esim. ulkoinen ohjaus / kalenteri).",
    "L1_VAPAA_PUDOTUS_HUONE":
        "Huonelämpötilan pudotus vapaassa ohjauksessa.",
    "L1_PALUUVEDEN_MINIMIRAJA":
        "Paluuveden sallittu alin lämpötila. Suojaa kattilaa liian kylmältä paluuvedeltä.",
    "L1_PALUUVEDEN_MAKSIMIRAJA":
        "Paluuveden sallittu ylin lämpötila. Rajoittaa lämmön talteenottoa / kaukolämmön paluuta.",
    "L1_MENOVEDEN_MAKS_MUUTOSNOPEUS":
        "Kuinka nopeasti menovesi saa muuttua (°C tunnissa). Hitaampi = tasaisempi, "
        "nopeampi = reagoi herkemmin.",
    "L1_MENOVEDEN_MAKS_POIKKEAMA":
        "Suurin sallittu poikkeama menoveden tavoitteesta ennen kuin säädin korjaa.",
    "L1_SYYSKUIVAUS_ULKOL_RAJA":
        "Ulkolämpötila, jonka alapuolella syyskuivaus pitää lämmitystä yllä kosteuden "
        "poistamiseksi syksyllä.",
    "L1_HUONE_ALARAJAHAL":
        "Jos huonelämpötila laskee tämän alle, säädin antaa hälytyksen.",
    "L1_HUONE_YLARAJHAL":
        "Jos huonelämpötila nousee tämän yli, säädin antaa hälytyksen.",
    "L1_HUONE_JAATYMISHAL":
        "Jäätymisvaaran hälytysraja huoneelle. Suojaa putkistoa pakkaselta.",
    "L1_VESI_ALARAJAHAL":
        "Menoveden alarajan hälytys – varoittaa liian kylmästä lämmitysvedestä.",
    "L1_PALUUVESI_ALARAJAHAL":
        "Paluuveden alarajan hälytys.",
    "VARAAJA_ALARAJAHAL": "Varaajan lämpötilan alaraja, jonka alituksesta tulee hälytys.",
    "VARAAJA_YLARAJAHAL": "Varaajan lämpötilan yläraja, jonka ylityksestä tulee hälytys.",
    "KATTILA_ALARAJAHAL": "Kattilan lämpötilan alarajahälytys.",
    "KATTILA_YLARAJAHAL": "Kattilan lämpötilan ylärajahälytys.",
    "AURINKOKERAIN_ALARAJAHAL": "Aurinkokeräimen alarajahälytys.",
    "AURINKOKERAIN_YLARAJAHAL": "Aurinkokeräimen ylärajahälytys.",
}

# Keyword-based fallback so every parameter gets at least a generic explanation.
EXPLAIN_HINTS = [
    ("ASETUSARVO", "Tavoitearvo, jota säädin pyrkii ylläpitämään."),
    ("PUDOTUS", "Kuinka paljon lämpötilaa lasketaan säästöjaksolla."),
    ("ALARAJAHAL", "Hälytysraja: alitus laukaisee hälytyksen."),
    ("YLARAJAHAL", "Hälytysraja: ylitys laukaisee hälytyksen."),
    ("YLARAJHAL", "Hälytysraja: ylitys laukaisee hälytyksen."),
    ("JAATYMIS", "Jäätymissuojan raja pakkasvaurioiden estämiseksi."),
    ("MINIMIRAJA", "Sallittu alin arvo."),
    ("MAKSIMIRAJA", "Sallittu ylin arvo."),
    ("MUUTOSNOPEUS", "Kuinka nopeasti arvo saa muuttua ajassa."),
    ("POIKKEAMA", "Suurin sallittu ero tavoitteesta ennen korjausta."),
    ("VIIVE", "Viiveaika ennen toiminnon käynnistymistä."),
    ("AIKA", "Aikaan liittyvä asetus (minuutteina, ellei toisin mainita)."),
    ("MENOVE", "Lämmitysverkkoon lähtevän veden lämpötila-asetus."),
    ("PALUUVE", "Lämmitysverkosta palaavan veden lämpötila-asetus."),
    ("HUONE", "Huonelämpötilaan liittyvä asetus."),
    ("VARAAJA", "Lämminvesivaraajan asetus."),
    ("KATTILA", "Kattilan asetus."),
    ("AURINKO", "Aurinkolämmön asetus."),
    ("VENTTIIL", "Säätöventtiilin ohjaus (0–100 %)."),
    ("RELE", "Releohjauksen asetus (päälle/pois tai toimintatila)."),
    ("SMS", "Tekstiviesti-/GSM-asetus etähallintaan."),
    ("PIN", "Laitteen lukituksen PIN-koodi."),
    ("KIELI", "Näytön kieliasetus."),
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
    (r"^L1_.*HAL$|^L1_.*JAATYMIS", "Lämmitys L1 – hälytysrajat"),
    (r"^L1_", "Lämmitys L1"),
    (r"VARAAJA|KATTILA|AURINKO", "Varaaja / kattila / aurinko"),
    (r"^HB_", "Jäähdytys / pumppu (HB)"),
    (r"^RELE", "Releohjaukset"),
    (r"HAL$|HALYT", "Hälytykset"),
    (r"SMS|MODEEMI|OPERAATTORI|^PIN|LUKITUS|SANOMA|LAITETUNNUS", "Viestit / GSM / lukitus"),
    (r"MITT|VAYLA", "Mittaus- ja väyläasetukset"),
    (r"VENTTIIL", "Venttiilin ohjaus"),
    (r"KESKILAMPO|VUOROKAUDEN|LASKURI|TARKISTETTU|ENSIKAYNN", "Tila / laskurit (vain luku)"),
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
    return "Yleiset asetukset"


def scale_hint(raw_name: str, mn, mx):
    """Return (scale, unit, decimals) display hint. Raw value * scale = shown."""
    n = raw_name.upper()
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
            raise ValueError("EH-800 USB-laitetta ei löytynyt (EB03:0920). "
                             "Kytke kaapeli ja yritä uudelleen.")
        if len(ports) > 1:
            raise ValueError("Useita EH-800-laitteita; valitse portti.")
        return ports[0]

    def _dev(self, d):
        return OumanUSB(self._port(d))

    # ---- dispatch ------------------------------------------------------------
    def handle(self, action, d):
        with self.lock:
            fn = getattr(self, "do_" + action.replace("-", "_"), None)
            if fn is None:
                raise ValueError("Tuntematon EH-800-toiminto")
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
            default = MEAS_NAMES[i] if i < len(MEAS_NAMES) else f"Mittaus {i + 1}"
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
        order = [g for _, g in GROUPS] + ["Yleiset asetukset"]
        ordered = [dict(group=g, items=groups[g])
                   for g in dict.fromkeys(order) if g in groups]
        for g in groups:
            if g not in {o["group"] for o in ordered}:
                ordered.append(dict(group=g, items=groups[g]))
        return dict(groups=ordered, count=len(items))

    def do_get(self, d):
        return self._dev(d).get_property(int(d["id"]))

    # ---- writes --------------------------------------------------------------
    def _record(self, entry):
        entry = dict(entry, id=entry.get("entry_id") or uuid_hex(),
                     at=datetime.now().isoformat(timespec="seconds"))
        with open(self.journal, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def do_set(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Salli muutokset ensin (testilaite).")
        dev = self._dev(d)
        pid = int(d["id"])
        cur = dev.get_property(pid)
        if cur["min"] is None or cur["max"] is None or cur["max"] <= cur["min"]:
            raise ValueError("Tätä arvoa ei voi muuttaa (ei säätöaluetta).")
        try:
            value = int(round(float(str(d.get("value")).replace(",", "."))))
        except (TypeError, ValueError):
            raise ValueError("Anna kokonaisluku.")
        if value < cur["min"] or value > cur["max"]:
            raise ValueError(f"Sallittu alue on {cur['min']}–{cur['max']}.")
        after = dev.set_property(pid, value)
        result = "ok" if after["value"] == value else "mismatch"
        return self._record(dict(
            kind="property", id_prop=pid, name=after["name"],
            label=humanize(after["name"]), previous=cur["value"],
            written=value, readback=after["value"], result=result,
            min=after["min"], max=after["max"], entry_id=d.get("entry_id")))

    def do_undo(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Vahvista kirjoitusoikeus testilaitteeseen.")
        target = next((e for e in self.changes() if e["id"] == d.get("undo")), None)
        if target and target.get("kind") == "name":
            return self._undo_name(d, target)
        if target and target.get("kind") == "image":
            return self._undo_image(d, target)
        if not target or target.get("kind") != "property":
            raise ValueError("Muutosta ei löytynyt.")
        if target.get("previous") is None:
            raise ValueError("Aiempaa arvoa ei tallennettu, palautus ei onnistu.")
        dev = self._dev(d)
        pid = int(target["id_prop"])
        after = dev.set_property(pid, int(target["previous"]))
        return self._record(dict(
            kind="property", id_prop=pid, name=after["name"],
            label=target.get("label"), previous=target.get("readback"),
            written=target["previous"], readback=after["value"],
            result="ok" if after["value"] == target["previous"] else "mismatch",
            undo_of=target["id"]))

    def changes(self):
        if not self.journal.exists():
            return []
        out = []
        for line in self.journal.read_text().splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return out

    def do_changes(self, d):
        return dict(changes=list(reversed(self.changes())))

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
        raise ValueError("Raakatiedostojen kirjoitus on poistettu. Vaihda kuva Taustakuvat-osiosta.")

    def _write_image(self, dev, name, new_bytes):
        res = dev.upload_to_device(name, new_bytes)
        back = dev.download_from_device(name)
        ok = len(back) >= len(new_bytes) and ouman_image.same_pixels(new_bytes, back[:len(new_bytes)])
        return res, ok

    def do_image_write(self, d):
        """Replace the pixels of one display image. Header, size and palette stay as they are."""
        if d.get("authorized") is not True:
            raise ValueError("Salli muutokset ensin.")
        name = str(d.get("name") or "")
        if not IMAGE_RE.match(name):
            raise ValueError("Virheellinen kuvan nimi.")
        if name.lower() == "start.bmp" and d.get("confirm_start") is not True:
            raise ValueError("Käynnistyskuva näkyy vain käynnistyksessä. Vahvista sen vaihto erikseen.")
        grey = base64.b64decode(str(d.get("grey") or ""), validate=True)
        dev = self._dev(d)
        listed = {f["name"]: f["size"] for f in dev.list_files().get("files", [])}
        if name not in listed:
            raise ValueError("Kuvaa ei löytynyt laitteelta.")
        original = dev.download_from_device(name)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self._backup_dir() / f"{stamp}-{name}"
        backup.write_bytes(original)
        new_bytes = ouman_image.encode_like(original, grey)  # refuses a wrong size
        if new_bytes == original:
            return dict(kind="image", name=name, result="unchanged", backup=str(backup))
        res, ok = self._write_image(dev, name, new_bytes)
        return self._record(dict(kind="image", name=name, label=f"Kuva {name}", id_prop=name,
                                 previous=f"{len(original)} t", written=f"{len(new_bytes)} t",
                                 readback="sama" if ok else "eri", result="ok" if ok else "mismatch",
                                 backup=str(backup), blocks=res.get("blocks")))

    def _undo_image(self, d, target):
        backup = Path(target.get("backup") or "")
        if not backup.is_file() or backup.parent != self._backup_dir():
            raise ValueError("Varmuuskopiota ei löytynyt.")
        original = backup.read_bytes()
        ouman_image.info(original)
        dev = self._dev(d)
        res, ok = self._write_image(dev, target["name"], original)
        return self._record(dict(kind="image", name=target["name"], label=f"Kuva {target['name']}",
                                 id_prop=target["name"], previous="muutettu", written="varmuuskopio",
                                 readback="sama" if ok else "eri", result="ok" if ok else "mismatch",
                                 backup=str(backup), undo_of=target["id"]))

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
        raise ValueError("Tekstitiedoston uudelleenkirjoitus on poistettu: se jätti näytön tekstit "
                         "sekaisin uudelleenkäynnistykseen asti. Vaihda nimet Nimet-osiosta.")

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
                rows.append(dict(id=pid, label=label, name="", text=None, error="Ei vastausta"))
        return dict(rows=rows)

    def do_rename(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Salli muutokset ensin.")
        pid = int(d["id"])
        if pid not in TEXT_PROPS:
            raise ValueError("Tätä nimeä ei voi muuttaa.")
        text = str(d.get("text") or "")
        if not TEXT_OK.match(text):
            raise ValueError("Nimen pitää olla yksi sana (1–20 merkkiä, ei välilyöntejä eikä |-merkkiä).")
        dev = self._dev(d)
        before = dev.get_text(pid)
        if d.get("expected") is not None and d["expected"] != before["text"]:
            raise ValueError(f"Nimi on muuttunut laitteella (nyt “{before['text']}”). Lue nimet uudelleen.")
        try:
            dev.set_text(pid, text)
        except RuntimeError:
            pass  # reply not understood; the readback below decides and the entry stays undoable
        after = dev.get_text(pid)
        return self._record(dict(kind="name", id_prop=pid, name=after["name"], label=TEXT_PROPS[pid],
                                 previous=before["text"], written=text, readback=after["text"],
                                 result="ok" if after["text"] == text else "mismatch"))

    def _undo_name(self, d, target):
        pid = int(target["id_prop"])
        previous = (target.get("previous") or "").strip()
        word = previous.split(" ")[0] if previous else ""
        if not TEXT_OK.match(word):
            raise ValueError("Aiempaa nimeä ei voi kirjoittaa takaisin tämän liitännän kautta.")
        dev = self._dev(d)
        try:
            dev.set_text(pid, word)
        except RuntimeError:
            pass  # settled by the readback
        after = dev.get_text(pid)
        entry = dict(kind="name", id_prop=pid, name=after["name"], label=target.get("label"),
                     previous=target.get("readback"), written=word, readback=after["text"],
                     result="ok" if after["text"] == previous else ("partial" if after["text"] == word else "mismatch"),
                     undo_of=target["id"])
        if word != previous:
            entry["note"] = "Alkuperäisessä nimessä oli useampi sana; USB-liitäntä tallentaa vain ensimmäisen."
        return self._record(entry)


def uuid_hex():
    import uuid
    return uuid.uuid4().hex[:12]
