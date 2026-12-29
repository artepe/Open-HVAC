"""The base of an Ouflex application, built from named fields. No transport.

A base has what a new controller has before anyone programs it: the I/O card, network and services, users,
alarm routing, the menus for all of these and the Modbus map. Every object is made here. Only the identity,
the network settings, the phone numbers and the codes come from a backup of the user's own controller.
Without a backup the result is a draft, which runs in the simulation but cannot be sent.
"""

import argparse
import copy
import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import ouflex_model as model
from ouflex_blocks import CATALOG, PORTS, PREFIX, library, library_path
from ouflex_model import BOARD, MAP, XML, Device, Property, Record, TextObject, read_files, reference, require, xml_bytes

DEVICE, VIEW, USER, ETHERNET, SMS = 33554538, 122486784, 554500096, 562888704, 567083008
LANGUAGE, UI, MESSAGES = 571277312, 571277313, 571277314
BACNET, BUS, TCP, SNMP = 575668224, 588054528, model.UNIT, 596443136
CARD_ALARM, PROGRAM, ROUTING, SERIAL, LOG, UNITS = 38600704, 67436544, 72155136, 537722880, 558694400, 549781505
AI, AO, DI, DO = 851968, 5046272, 13434880, 17629184
INPUTS = {AI + i: f"UI {i + 1}" for i in range(16)} | {DI: "DI 1", DI + 1: "DI 2", DI + 2: "PFI"}
OUTPUTS = {AO + i: f"AO {i + 1}" for i in range(6)} | {DO + i: f"TR {i + 1}" for i in range(4)} | \
    {DO + 4 + i: f"R{i + 1}" for i in range(6)}
PHYSICAL = 0, 1, 3, 4  # ID classes of the points on the I/O card
OWN = DEVICE, ETHERNET, SMS, *range(USER, USER + 4)  # objects that a finished application takes from a backup
CODES = 587, 608, 609  # access codes of the services
LISTENS = 502, 503, 504, 505  # TCP ports of the Modbus map and of the three gateways
MODBUS_BUSES = (("modbus", 262144, 2, SERIAL + 2), ("modbus2", 524288, 3, SERIAL + 3))

FOLDERS = {**dict.fromkeys(range(6), "processobjects"), 9: "alarmobjects", 16: "programobjects", 135: "configurationobjects/first", 137: "configurationobjects/first",
           140: "configurationobjects/first"}  # others are in configurationobjects

COUNTED = {2: "analog values", 5: "on/off values", 9: "alarms", 17: "schedules", 29: "menu pages", 131: "internal points"}
# The largest of each kind in two original projects for this controller. Larger ones may work, but nobody has tried them.
KNOWN = {"object name": 62, "display text of a value": 38, "display text of an alarm": 48, "display text of a schedule": 14, "menu title": 27,
         "menu label": 67, "form of a menu row": 216, "rows on a menu page": 37, "menu pages": 71, "analog values": 104, "on/off values": 16,
         "alarms": 21, "schedules": 12, "internal points": 1141, "groups": 18, "blocks": 211, "blocks in a group": 83, "pins in a group": 848,
         "Modbus rows": 299}

# Texts are written "English|Finnish". A text without the line is the same in both.
ON_OFF = {0: "Off|Pois", 1: "On|Päällä"}
TEAMS = {i: f"Team {i}|Ryhmä {i}" for i in (1, 2, 3)}
NETWORK = {0: "Offline|Ei yhteyttä", 1: "Local network|Lähiverkko", 2: "Internet", 3: "Ouman Access"}
MENU_UNITS = {"°C": 0, "%": 1, "s": 2, "min": 3, "bar": 4}
# The input form of a text: a code for the allowed characters and the length.
PHONE, ADDRESS, CODE, NAME = (17, 20), (262153, 16), (1, 4), (262159, 16)
ALARM_PRIORITIES = {1: "Emergency|Hätä", 2: "Danger|Vaara", 3: "Fault|Vika", 4: "Service|Huolto", 5: "Info"}
ROW_PARTS = "AL PT VO VR V2 OP MI MA MC UN DS BV PI FG TL EN IN".split()  # in the order of the original applications


def layout(**parts):
    """The presentation of a menu row."""
    return "{" + "".join(f"{key}({parts[key]}({{" if key == "EN" else f"{key}={parts[key]}{{" for key in ROW_PARTS if key in parts)


class Package:
    """The files of one application, collected object by object."""

    def __init__(self, language="en", libraries=None):
        require(language in ("en", "fi"), "the language must be en or fi")
        self.language, self.libraries, self.draft = language, libraries, False
        self.objects, self.paths, self.roles, self.pages = {}, {}, {}, {}
        self.card, self.registers = [], []
        self.root = ET.Element("applications")
        ET.SubElement(self.root, "number_of_applications").text = "0"

    def text(self, words):
        english, _, finnish = words.partition("|")
        return finnish if finnish and self.language == "fi" else english

    def states(self, names):
        return "$".join(f"{self.text(name)}#{number}" for number, name in names.items())

    # Objects

    def put(self, role, obj, group=None, folder=None):
        """Add a finished text object or value record."""
        oid, kind = obj.oid, obj.oid >> 22
        require(oid not in self.objects, f"two objects with the ID {oid}")
        name = obj.kind if isinstance(obj, Record) else "deviceobject" if kind == 8 else f"Object{oid}"
        if kind == 8:
            folder = "objects/deviceobject"
        elif group:
            folder = f"objects/{group}/{'alarmobjects' if kind == 9 else 'objects'}"
        else:
            folder = "objects/basicobjects/" + (folder or FOLDERS.get(kind, "configurationobjects"))
        self.objects[oid], self.paths[oid], self.roles[oid] = obj, f"{folder}/{name}", role
        return oid

    def add(self, role, oid, name, numbered=None, *, group=None, folder=None, **values):
        """Add a new text object from its named or numbered properties."""
        for key in ("texts", "description"):
            if key in values:
                value = values[key]
                values[key] = self.text(value) if isinstance(value, str) else [self.text(item) for item in value]
        return self.put(role, TextObject.build(oid, name, numbered, **values), group, folder)

    def alarm(self, oid, name, text, source, *, entry=5, leave=5, value=1, priority=1, route=1, shows=0, category=0, group=None):
        """An alarm that starts when the source has had the value for the entry delay in seconds."""
        return self.add("alarm", oid, name, group=group, usage=1024, persistent=1, texts=[text], source=source,
                        condition=(65, entry, leave, 11, 1, value), priority=priority,
                        category=category, shown_object=shows, alarm_group=route)

    # Menu pages

    def page(self, number, name, title="", rows=(), *, usage=0, role="menu"):
        """A menu page. More rows can be added to the list until the files are made."""
        require(number not in self.pages, f"two pages with the number {number}")
        self.pages[number] = dict(name=name, title=title, rows=list(rows), usage=usage, role=role)
        return VIEW + number

    def link(self, number, label, **more):
        return VIEW + number, 0, label, layout(PT=1, DS=0, **more)

    def heading(self, label):
        return 0, 85, label, layout(PT=16)

    def point(self, oid, label, prop=85, *, edit=False, level=None, hide=None, limits=None, manual=None, unit=None,
              decimals=0, form=None, states=None):
        """A row with a value. `hide` is (object, property, comparison, value) of a rule that hides the row."""
        parts = {} if level is None else dict(AL=level)
        parts["PT"] = 3 if edit else 2
        if hide:
            parts["VR"] = "|".join(map(str, hide))
        if limits:
            parts.update(MI=limits[0], MA=limits[1])
        if manual is not None:
            parts["MC"] = manual
        if unit in MENU_UNITS:
            parts["UN"] = MENU_UNITS[unit]
        parts.update(DS=decimals, BV=int(bool(limits) and limits[1] > 32767), PI=prop)
        if form:
            parts.update(FG=form[0], TL=form[1])
        if states:
            parts["EN"] = self.states(states)
        return oid, prop, label, layout(**parts)

    def alarm_row(self, oid, label, page=None):
        """An alarm in the settings: its state, and the page of its limits and delays if it has one."""
        row = f"{{AL=2{{PT={2 if page is None else 1}{{VO={oid}{{PI=662{{DS=0{{"
        if page is None:
            row += "BV=0{PI=662{"
        return oid if page is None else VIEW + page, 662, label, row + f"EN({self.states(ON_OFF)}({{"

    def schedule_rows(self, oid, states):
        """The rows of the page of one schedule, and the row of another page that leads there."""
        shown = f"DS=0{{BV=0{{PI=%d{{EN({self.states(states)}({{"
        rows = [(oid, 85, "Now|Nyt", "{PT=2{MC=0{" + shown % 85)]
        for prop, label in ((604, "Week|Viikko-ohjelma"), (543, "Exceptions|Poikkeuskalenteri"), (588, "Special days|Erikoispäivät")):
            rows.append((oid, prop, label, "{PT=3{" + shown % prop))
        return rows, f"{{PT=1{{VO={oid}{{EN({self.states(states)}({{DS=0{{"

    # Modbus map and programs

    def register(self, address, oid, prop=85, *, count=1, signed=False, scale=1, write=False):
        self.registers.append((oid, 0, 0, address, 65535, count, 3, int(signed), prop, scale, int(write)))

    def group(self, name, interval):
        """A new program group, which runs every `interval` milliseconds."""
        model.safe_name(name)
        index = len(self.root) - 1
        self.add("program", PROGRAM + index, name, usage=32768)
        self.root[0].text = str(index + 1)
        return ET.SubElement(self.root, "application", name=name, priority="0", execution_interval=str(interval),
                             number_of_primitives="0")

    def block(self, group, name, kind, wires):
        """A function block. `wires` gives the object and property of its connected pins."""
        ports = PORTS[kind]
        require(wires.keys() <= ports.keys(), f"{kind} has no pin {sorted(wires.keys() - ports.keys())}")
        block = ET.SubElement(group, "primitive", name=name, filename=PREFIX + kind, number_of_pins="0")
        for port in ports.values():
            if port.direction == "internal" and not any(ports[pin].direction == "internal" for pin in wires):
                continue
            oid, prop = wires.get(port.name, (0, 0))
            way = 2 if port.written else dict(input=0, output=1, internal=4)[port.direction]
            ET.SubElement(block, "pin", name=port.name, type=str(way), object_id=str(oid), property_id=str(prop),
                          arrayindex="4294967295")
        block.set("number_of_pins", str(len(block)))
        group.set("number_of_primitives", str(len(group)))
        return block

    # The finished files

    def files(self):
        """All files of the application. A draft has no library files if none were given."""
        for number, page in self.pages.items():
            if VIEW + number not in self.objects:
                rows = page["rows"]
                self.add(page["role"], VIEW + number, page["name"], usage=page["usage"], persistent=int(number < 100),
                         description=page["title"], items=[reference(oid, prop) for oid, prop, _, _ in rows],
                         labels=[self.text(label) for _, _, label, _ in rows], formats=[form for *_, form in rows])
        tables = defaultdict(list)
        for oid, obj in sorted(self.objects.items()):
            tables[self.paths[oid]].append(obj.encode())
        files = {path: b"".join(parts) for path, parts in tables.items()}
        files[XML] = xml_bytes(self.root)
        files[BOARD] = card_file(self.card)
        files[MAP] = map_file(self.registers)
        for bus, _, port, _ in MODBUS_BUSES:
            files[f"configurations/{bus}/DUMMY.txt"] = lines("# device type, points, serial, address, port, reset register, name",
                                                             f"Header;DUMMY;0000;00;255;{port:02d};00;DUMMY")
        kinds = {block.get("filename").removeprefix(PREFIX) for app in self.root[1:] for block in app}
        if self.libraries is not None:
            files.update({library_path(kind): library(self.libraries, kind) for kind in kinds & CATALOG.keys()})
        return files

    def build(self):
        """The files and their model, after all checks."""
        files = self.files()
        device = Device(files, libraries=self.libraries is not None)
        device.audit()
        device.check_values()
        require(not device.empty_texts(), "a value has an empty display text")
        missing = references(device).keys() - device.objects.keys()
        require(not missing, f"references to missing objects {sorted(missing)[:5]}")
        return files, device


def lines(*items):
    return "".join(item + "\r\n" for item in items).encode()


def map_file(registers):
    """The register map of the Modbus TCP server."""
    used = {}
    for row in registers:
        for address in range(row[3], row[3] + row[5]):
            require(0 < address < 65536 and address not in used, f"register {address} is used twice or out of range")
            used[address] = row[0]
    form = "%08d;%04d;%04d;%05d;%05d;%04d;%02d;%02d;%08d;%05d;%02d"
    return lines(f"Header;{len(registers):04d};",
                 "# object, poll register, interval, register, mask, count, type, signed, property, scale, write",
                 *(form % row for row in registers))


def card_file(rows):
    """The channels of the I/O card."""
    form = "%d;%04d;%05d;%04d;%04d;%05d;%04d;%02d;%02d;%08d;%05d;%06d;%010d;%04d;%04d;%04d;%04d;%04d;%02d"
    return lines("# device type, points, serial, address, port, reset register, name",
                 f"Header;OUMANIO;{len(rows):04d};00;255;04;94;BaseCard",
                 "# object, poll register, its mask, interval, register, mask, count, type, signed, property, scale, "
                 "pull-up, converter maximum, five setup registers, swap",
                 *(form % row for row in rows))


def io_card(p):
    """The 35 points of the card in their neutral state, and its fault alarm."""
    universal = dict(usage=131072, device_type="NTC10{0,184,7,1}", unit=62, minimum=-50, maximum=100, increment=0.05, value=-50)
    for oid, name in (INPUTS | OUTPUTS).items():
        n, kind = oid & 0xFFFF, oid >> 22
        if kind == 0:
            values, first = universal, 100 * n + 101
            p.card.append((oid, 99, 1 << n, 0, first, 65535, 2, 3, 1, 85, 1, 10000, 16777216, *range(first + 2, first + 7), 0))
        elif kind == 3:
            values, first = dict(usage=131072, device_type="DIGITAL{}"), (1700, 1800, 3500)[n]
            p.card.append((oid, 98, 1 << n, 0, first, 65535, 1, 3, 0, 85, 1, 10000, 16777216, *range(first + 3, first + 8), 0))
        elif kind == 1:
            values, first = dict(usage=131072, device_type="TX_OUT{0,10,10}", unit=98, maximum=100, increment=0.5), 100 * n + 1901
            p.card.append((oid, 0, 65535, 10, first, 65535, 2, 3, 1, 85, 1, 0, 0, first + 2, 0, 0, 0, 0, 0))
        else:
            values, first = dict(usage=131072, device_type="DIGITAL{}", minimum_off=1, minimum_on=1), 100 * n + 2500
            p.card.append((oid, 0, 65535, 10, first, 65535, 1, 3, 0, 85, 1, 0, 0, first + 3, 0, 0, 0, 0, 0))
        p.add("I/O card", oid, name, texts=[name], **values)
    p.alarm(CARD_ALARM, "BaseCard_Error", "The I/O card does not answer|I/O-kortti ei vastaa", (106, BUS, 597, 256),
            entry=10, leave=1, value=2, category=21)


def network(p, unit):
    """Serial ports, field buses, the Modbus TCP server and the services that are off."""
    ports = (("SerialPort1", "Display|Näyttö", "/dev/ttyS1", 115200, BACNET), ("SerialPort4", "RJ45", "/dev/ttyS4", 19200, BUS),
             ("SerialPort2", "A1 B1", "/dev/ttyS2", 9600, BUS + 1), ("SerialPort3", "A2 B2", "/dev/ttyS3", 9600, BUS + 2),
             ("UsbSerialPort", "USB modem|USB-modeemi", "/dev/ttyUSB0", 9600, SMS))
    for i, (name, text, port, speed, owner) in enumerate(ports):
        p.add("network", SERIAL + i, name, usage=4, persistent=1, description=text, port=port, speed=speed, parity=78, owner=owner)
    buses = (("ioextensionbus", 131072, 4, SERIAL + 1), *MODBUS_BUSES, ("tcpclient", 4194304, 0, 0))
    for i, (name, usage, number, port) in enumerate(buses):
        p.add("network", BUS + i, name, {594: number, 610: 100, 680: 1000}, usage=usage, persistent=1, writer=1, enabled=1,
              serial_port=port)
    p.add("network", BACNET, "Bacnet config", {572: 2, 573: 2, 578: 1}, usage=65536, description="BACCFG", serial_port=SERIAL)
    p.add("network", TCP, "ModbusTCPIPSlaveConfig",
          {649: 20, 650: 50, 651: 300, 676: LISTENS[0], 647: LISTENS[1], 648: LISTENS[2], 652: LISTENS[3], 677: unit},
          usage=2097152, persistent=1, description="MBSLAVE", enabled=1)
    p.add("network", SNMP, "SnmpConfig", {689: 1}, usage=16384, persistent=1, description="SNMP", enabled=0)


def services(p, own):
    """Language, display and message services, users, logs and the ten routing schedules of the alarms."""
    words = own.get(VIEW)  # the display's own words, such as the names of the weekdays, are in a page of their own
    p.pages[0] = dict(rows=[])
    p.put("own settings", copy.deepcopy(words) if words else TextObject.build(VIEW, "Language"))
    links = f"{{NU={USER}{{LS={LANGUAGE}{{LB=13{{LE=117{{AA={VIEW + 12}{{DO={DEVICE}{{UL={UNITS}"
    for oid, name, page, numbered, values in (
            (LANGUAGE, "LanguageService", 0, {589: "0:4,"}, dict(usage=1065984)),
            (UI, "UIService", 31, {589: links, 590: "localUI"}, dict(persistent=1, writer=2)),
            (MESSAGES, "SMSService", 32, {589: links}, dict(usage=1048576, persistent=1))):
        if oid in own:
            kept = own[oid].fields(every=True)
            numbered |= {number: kept[number] for number in (*CODES, *([589] if oid == LANGUAGE else []))}
        p.add("services", oid, name, numbered | {565: [VIEW + page]}, description="UISRVC", **values)
    for i, name in enumerate(("AlarmLog", "EventLog", "SMSLog", "SystemLog")):
        p.add("logs", LOG + i, name, {522: (1, 2, 4, 3)[i]}, usage=16, persistent=1)
    for i in range(10):
        p.add("alarm routing", ROUTING + i, f"Group_{i + 1}", usage=16384, persistent=1, writer=2,
              texts=[f"Group {i + 1}|Ryhmä {i + 1}"], value=("A", 0), schedule_default=("A", 0),
              special_days=[model.changes((0, 0, 0))] * 7)
    units = p.states({i: unit for unit, i in MENU_UNITS.items()})
    p.put("menu", Record.softpoint(UNITS, b"Units", 10, f"{{EN({units}(".encode()))


def own_settings(p, own):
    """The parts that belong to one controller, or empty ones for a draft."""
    for oid in OWN:
        if oid in own:
            p.put("own settings", copy.deepcopy(own[oid]))
        elif oid == DEVICE:
            scalar = ((75, "N", b"%d" % DEVICE), (77, "I", model.DRAFT), (79, "O", b"8"))
            p.put("own settings", TextObject([Property(n, tag, 0, [(0, [value])]) for n, tag, value in scalar], b"\r\n", True))
        else:
            name = {ETHERNET: "EthernetPort", SMS: "SMSConfig", USER: "NetworkUser"}.get(oid) or f"User_{oid - USER}"
            p.add("own settings", oid, name, **(dict(serial_port=SERIAL + 4) if oid == SMS else {}))
    p.draft = not own


def system_pages(p):
    """The menus of the base. Pages 0–99 belong to the base and an application begins from 100."""
    port, yes = (1, 65535), {1: "On|Päällä", 0: "Off|Pois"}
    link, point = p.link, p.point

    def edit(oid, prop, label, **more):
        return point(oid, label, prop, edit=True, **more)

    p.page(1, "SMSSettings", "Text messages|Tekstiviestit", [
        edit(SMS, 556, "Message centre number|Viestikeskuksen numero", form=PHONE),
        edit(SMS, 555, "PIN of the SIM card|SIM-kortin PIN", form=CODE),
        point(SMS, "Signal|Kenttä", 636, states={5: "Excellent|Erinomainen", 4: "Good|Hyvä", 3: "Moderate|Kohtalainen",
                                                2: "Weak|Heikko", 1: "Very weak|Hyvin heikko", 0: "No network|Ei verkkoa",
                                                -1: "Not started|Ei käynnistynyt"}),
        point(SMS, "Modem|Modeemi", 625, states={0: "OK", 1: "Not connected|Ei kytketty", 2: "Fault|Vika", 3: "PIN fault|PIN-virhe"}),
        edit(SMS, 605, "Device ID|Laitetunnus", form=NAME)])
    p.page(2, "IP_Settings", "IP settings|IP-asetukset", [
        edit(ETHERNET, 550, "DHCP", states=yes), edit(ETHERNET, 548, "Gateway|Yhdyskäytävä", form=ADDRESS),
        edit(ETHERNET, 547, "Subnet mask|Aliverkon peite", form=ADDRESS), edit(ETHERNET, 546, "IP address|IP-osoite", form=ADDRESS),
        edit(ETHERNET, 551, "Name server|Nimipalvelin", form=ADDRESS)])
    p.page(3, "AccessSettings", "Remote access|Etäyhteys", [
        edit(ETHERNET, 682, "In use|Käytössä", states=yes), point(ETHERNET, "Address|Osoite", 681), point(ETHERNET, "Name|Nimi", 683),
        point(ETHERNET, "Connection|Yhteys", 684, states=NETWORK)])
    p.page(4, "ModbusTCP_IP_Gateway", "Modbus gateways|Modbus-yhdyskäytävät", [
        edit(TCP, prop, f"Modbus {i} port|Modbus {i}, portti", limits=port) for i, prop in enumerate((647, 648, 652), 1)])
    p.page(6, "ModbusTCP_IP_Settings", "Modbus TCP", [
        edit(TCP, 676, "Port|Portti", limits=port), edit(TCP, 677, "Unit ID|Laitetunnus", level=4, limits=(1, 247)),
        edit(TCP, 649, "Most connections|Yhteyksiä enintään", limits=(1, 100)),
        edit(TCP, 651, "Idle time|Aikakatkaisu", limits=(0, 500)), edit(TCP, 646, "Allowed address|Sallittu osoite"),
        edit(TCP, 581, "In use|Käytössä", states=yes), link(4, "Gateways|Yhdyskäytävät")])
    p.page(7, "SNMP_Settings", "SNMP", [
        edit(SNMP, 546, "Receiver|Vastaanottaja", form=ADDRESS), edit(SNMP, 581, "In use|Käytössä", states=yes),
        edit(SNMP, 689, "Repeat (min)|Toisto (min)")])
    p.page(8, "EthernetSettings", "Network|Verkko", [
        point(ETHERNET, "IP address|IP-osoite", 546, form=ADDRESS), point(ETHERNET, "Connection|Yhteys", 684, states=NETWORK),
        link(2, "IP settings|IP-asetukset"), link(3, "Remote access|Etäyhteys"), link(6, "Modbus TCP"), link(7, "SNMP"),
        edit(ETHERNET, 670, "FTP", states=yes)])
    p.page(9, "DisplaySettings", "Display|Näyttö", [
        (DEVICE, 0, "Version|Versio", layout(PT=10, DS=0, PI=0)), (DEVICE, 626, "Contrast|Kontrasti", layout(PT=14, DS=0, PI=626))])
    p.page(10, "DeviceTypeInfo", "Device|Laite", [
        point(DEVICE, "Serial number|Sarjanumero", 631), point(DEVICE, "Application|Sovellus", 12),
        point(DEVICE, "Device version|Laitteen versio", 629), (DEVICE, 1000, "Display|Näyttö", layout(PT=10, DS=0, PI=1000)),
        point(DEVICE, "I/O card program|I/O-kortin ohjelma", 616, level=4), point(DEVICE, "Platform|Alusta", 630, level=4)])
    p.page(11, "SystemSettings", "System settings|Järjestelmäasetukset", [
        edit(DEVICE, 57, "Time|Kellonaika"), edit(DEVICE, 56, "Date|Päivämäärä"), link(1, "Text messages|Tekstiviestit"),
        link(8, "Network|Verkko"), link(9, "Display|Näyttö"), link(10, "Device|Laite"),
        edit(UI, 609, "Lock code|Lukituskoodi", states={1: "In use|Käytössä", 0: "Not in use|Ei käytössä"}),
        edit(UI, 608, "Change the code|Vaihda koodi", hide=(UI, 609, 0, 0), form=CODE),
        edit(DEVICE, 624, "Backups|Varmuuskopiot", level=3,
             states={1: "Restore factory settings|Palauta tehdasasetukset", 2: "Restore the backup|Palauta varmuuskopio",
                     255: "Make a backup|Tee varmuuskopio"})])
    p.page(12, "ActiveAlarms", usage=1024)
    p.page(13, "AlarmHistory", usage=1024)
    routing = {0: "No one|Ei kukaan"} | TEAMS
    p.page(14, "AlarmRoutingSchedule", "Routing schedule|Reititysaikaohjelma", [row for i in range(10) for row in (
        point(ROUTING + i, f"Group {i + 1} now|Ryhmä {i + 1} nyt", manual=0, states=routing),
        edit(ROUTING + i, 604, f"Group {i + 1} week|Ryhmä {i + 1} viikko", states=routing))])
    for i in (1, 2, 3):
        p.page(14 + i, f"Team{i}", TEAMS[i], [
            *(edit(USER + i, prop, f"Phone {n}|Puhelin {n}", form=PHONE) for n, prop in enumerate((585, 655, 656, 657, 658), 1)),
            edit(USER + i, 659, "Next if no reply|Seuraava, jos ei vastaa", states={0: "No one|Ei kukaan"} | TEAMS)])
    p.page(18, "Users", "Alarm receivers|Hälytysten vastaanottajat", [link(14 + i, TEAMS[i]) for i in (1, 2, 3)])
    p.page(19, "SoundAlarms", "Device alarms|Laitehälytykset", [
        p.alarm_row(CARD_ALARM, "The I/O card does not answer|I/O-kortti ei vastaa")])
    p.page(20, "AlarmParameters", "Alarm settings|Hälytysten asetukset", [link(19, "Device alarms|Laitehälytykset")])
    p.page(21, "Alarms", "Alarms|Hälytykset", [
        (VIEW + 12, 0, "Active alarms|Aktiiviset hälytykset", layout(PT=5, DS=0)),
        (VIEW + 13, 0, "Alarm history|Hälytyshistoria", layout(PT=5, DS=0)),
        (VIEW + 13, 210, "Clear the history|Tyhjennä historia", layout(PT=7, DS=0)),
        link(14, "Routing schedule|Reititysaikaohjelma"), link(18, "Receivers|Vastaanottajat"),
        link(20, "Alarm settings|Hälytysten asetukset")])
    channels = [p.heading("INPUTS|TULOT")]
    for oid, name in (INPUTS | OUTPUTS).items():
        if oid == AO:
            channels.append(p.heading("OUTPUTS|LÄHDÖT"))
        channels.append(point(oid, name, manual=0, **{0: dict(limits=(-50, 100), unit="°C", decimals=1), 1: dict(limits=(0, 100), unit="%")}
                              .get(oid >> 22, dict(states=ON_OFF))))
    p.page(22, "WiringInfo", "I/O points|I/O-pisteet", channels)
    p.page(30, "PointInfo", "Points|Pisteet", [link(22, "I/O points|I/O-pisteet")])
    p.page(31, "Start", rows=[link(11, "System settings|Järjestelmäasetukset", IN="settings"), link(21, "Alarms|Hälytykset", IN="alarms"),
                              link(30, "Points|Pisteet", IN="info")])
    p.page(32, "KeyWords", rows=[(VIEW + 12, 0, "ACTIVE ALARMS|AKTIIVISET HÄLYTYKSET", layout(PT=5, DS=0)),
                                 (VIEW + 13, 0, "ALARM HISTORY|HÄLYTYSHISTORIA", layout(PT=5, DS=0))])


def base_map(p):
    """The registers of the device, the I/O points and the routing schedules, at the factory addresses."""
    for address, prop, count in ((1, 56, 4), (5, 57, 2), (7, 671, 2), (9, 672, 2), (11, 673, 1), (12, 674, 1), (13, 675, 1)):
        p.register(address, DEVICE, prop, count=count, write=True)
    p.register(50, 0, 688, write=True)
    p.register(51, 0, 632, write=True)
    for i, oid in enumerate((*INPUTS, *OUTPUTS)):
        analog = oid >> 22 == 0
        p.register(200 + 2 * i, oid, count=2, signed=True, scale=10 if analog else 1)
        # Out of service for an input, manual control for an output.
        p.register(270 + i, oid, 81 if oid in INPUTS else 87, scale=10 if analog else 1, write=True)
    p.register(305, CARD_ALARM, 100000)
    for i in range(10):
        schedule_map(p, ROUTING + i, 10000 + 362 * i)


def schedule_map(p, oid, address):
    """The 362 registers of one schedule: value, state and the three lists of entries."""
    for offset, prop, count in ((0, 85, 1), (1, 81, 1), (2, 604, 120), (122, 543, 120), (242, 588, 120)):
        p.register(address + offset, oid, prop, count=count, signed=True)


def kept_objects(files, words=None):
    """The objects of a backup that belong to one controller.

    `words` are the files of another local application whose language the display uses.
    """
    objects, other = (Device(source, libraries=False).objects if source else {} for source in (files, words))
    missing = [oid for oid in (*OWN, LANGUAGE, UI, MESSAGES, VIEW) if oid not in objects]
    require(not missing, f"the backup lacks the objects {missing}")
    return {oid: (other if words and oid in (LANGUAGE, VIEW) else objects)[oid] for oid in (*OWN, LANGUAGE, UI, MESSAGES, VIEW)}


def base(language="en", *, own=None, unit=1, libraries=None):
    """A package with everything except program groups."""
    require(1 <= unit <= 247, "the Modbus unit ID must be from 1 to 247")
    p, own = Package(language, libraries), own or {}
    own_settings(p, own)
    io_card(p)
    network(p, unit)
    services(p, own)
    system_pages(p)
    base_map(p)
    return p


def references(device):
    """What refers to each object: a pin, a register, the I/O card, a page or another object."""
    found = defaultdict(set)
    for block, _, _, oid, _, _ in device.pins:
        found[oid].add("a block")
    for row in device.board:
        found[row[0]].add("the I/O card")
    for row in device.mapping:
        found[row[0]].add("the Modbus map")
    for oid, obj in device.objects.items():
        if isinstance(obj, Record) or oid >> 22 == 8:
            continue
        kind = "a menu page" if oid >> 22 == 29 else "an alarm" if oid >> 22 == 9 else "a setting"
        for prop in obj.properties:
            for _, values in prop.rows:
                if prop.tag in "TZ" and len(values) == 4:
                    found[int(values[1])].add(kind)
                elif prop.tag == "N" and prop.number != 75 or prop.number in (554, 565, 638):
                    found[int(values[0])].add(kind)
                elif prop.number == 589:
                    for part in values[0].split(b"{"):
                        key, _, value = part.partition(b"=")
                        if key in (b"NU", b"LS", b"AA", b"DO", b"UL"):
                            found[int(value)].add(kind)
    return {oid: sorted(kinds) for oid, kinds in found.items() if oid}


def sizes(device):
    """How large the parts of an application are: the size of the largest one of each kind and its name."""
    found = {}

    def note(what, size, name):
        if size > found.get(what, (0, ""))[0]:
            found[what] = size, name

    counts = Counter()
    for oid, obj in device.objects.items():
        kind, name = oid >> 22, obj.name.decode("utf-8", "replace")
        counts[COUNTED.get(kind)] += 1
        note("object name", len(obj.name), name)
        if isinstance(obj, Record):
            if obj.kind != model.SOFT:
                note("display text of a value", max(map(len, obj.fields()["texts"]), default=0), name)
        elif kind in (9, 17):
            note("display text of an alarm" if kind == 9 else "display text of a schedule", max((len(v[0]) for _, v in obj.one(586).rows), default=0), name)
        elif kind == 29:
            note("menu title", len(obj.scalar(28)), name)
            note("rows on a menu page", len(obj.one(210).rows), name)
            note("menu label", max((len(v[0]) for _, v in obj.one(210).rows), default=0), name)
            note("form of a menu row", max((len(v[0]) for _, v in obj.one(566).rows), default=0), name)
    for what, count in counts.items():
        if what:
            note(what, count, "")
    for group in device.root.findall("application"):
        note("blocks in a group", len(group), group.get("name"))
        note("pins in a group", sum(map(len, group)), group.get("name"))
    note("groups", len(device.root) - 1, "")
    note("blocks", len(device.blocks), "")
    note("Modbus rows", len(device.mapping), "")
    return found


def beyond(device):
    """What is larger than in the original projects."""
    return [f"{what}: {size}, at most {KNOWN[what]} in the original projects" + (f" ({name})" if name else "")
            for what, (size, name) in sizes(device).items() if size > KNOWN[what]]


def describe(package, device):
    """The report of a build: how many objects each role has, which ones nothing refers to and what is unusually large."""
    found = references(device)
    free = [f"{oid} {obj.name.decode()}" for oid, obj in sorted(device.objects.items())
            if oid not in found and oid >> 22 not in (8, 16)]
    return dict(draft=package.draft, objects=dict(Counter(package.roles.values())), registers=len(device.mapping),
                card=len(device.board), pages=len(package.pages), without_reference=free, beyond=beyond(device))


def main():
    parser = argparse.ArgumentParser(description="Show what the base of an application consists of. Writes nothing.")
    parser.add_argument("--backup", type=Path, help="Device folder of the user's own controller")
    parser.add_argument("--words", type=Path, help="another local Device folder whose display language is used")
    parser.add_argument("--language", choices=("en", "fi"), default="en", help="language of the menus of the base")
    args = parser.parse_args()
    try:
        words = read_files(args.words)[0] if args.words else None
        own = kept_objects(read_files(args.backup)[0], words) if args.backup else None
        package = base(args.language, own=own)
        package.block(package.group("Clock", 1000), "Clock.DateTime", "DateTime", {})
        print(json.dumps(describe(package, package.build()[1]), indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
