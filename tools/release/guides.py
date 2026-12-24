"""Render the complete guide and individual A4 sheets as vector PDFs."""
from io import BytesIO
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

if __package__:
    from .guide_data import SHEETS
else:
    from guide_data import SHEETS

W, H = A4
NAVY, INK, SLATE = "#102D42", "#173849", "#425D6B"
TEAL, SEA, PALE = "#006D62", "#25C4A6", "#E6F6F2"
BLUE, RUST, LINE = "#1864A1", "#AB4B17", "#CFDFE2"
WHITE, MIST = "#FFFFFF", "#F1F6F8"
pdfmetrics.registerFont(TTFont("Body", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("Bold", "VeraBd.ttf"))


class Page:
    def __init__(self, c):
        self.c = c

    def box(self, x, y, w, h, color, radius=0):
        self.c.setFillColor(HexColor(color))
        self.c.roundRect(x, H-y-h, w, h, radius, fill=1, stroke=0)

    def label(self, x, y, text, size=10, color=INK, bold=False, align="left"):
        font = "Bold" if bold else "Body"
        self.c.setFont(font, size)
        self.c.setFillColor(HexColor(color))
        writer = {"left": self.c.drawString, "center": self.c.drawCentredString,
                  "right": self.c.drawRightString}[align]
        writer(x, H-y, text)

    def line(self, x, y, x2, y2, color=LINE, width=1):
        self.c.setLineWidth(width)
        self.c.setStrokeColor(HexColor(color))
        self.c.line(x, H-y, x2, H-y2)

    def dot(self, x, y, r, color):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, H-y, r, stroke=0, fill=1)

    def paragraph(self, x, y, text, w, rows=3, size=10.4, leading=14, color=INK):
        lines = simpleSplit(text, "Body", size, w)
        if len(lines) > rows:
            raise ValueError(f"Too long for {rows} lines: {text}")
        for i, line in enumerate(lines):
            self.label(x, y+i*leading, line, size, color)

    def header(self, section):
        self.box(0, 0, W, 50, NAVY)
        for i, h in enumerate((10, 19, 13)):
            self.box(39+6*i, 25-h/2, 4, h, SEA, 2)
        self.label(67, 30, "OPEN HVAC", 13, WHITE, True)
        self.label(556, 29, section, 9.2, WHITE, True, "right")

    def footer(self, number, links=()):
        self.line(39, 788, 556, 788)
        x = 39
        for title, url in links:
            width = pdfmetrics.stringWidth(title, "Body", 8.3)
            assert x + width < 505, title
            self.label(x, 810, title, 8.3, TEAL)
            self.line(x, 812, x+width, 812, TEAL, .5)
            self.c.linkURL(url, (x, H-817, x+width, H-796), relative=0)
            x += width + 15
        self.label(556, 810, f"EN   /   {number:02}", 9, SLATE, True, "right")

    def symbol(self, x, y, kind):
        if kind == "ha":
            self.box(x-23, y-15, 46, 30, NAVY, 5)
            self.line(x-16, y-5, x+16, y-5, WHITE, 1.15)
            self.line(x-16, y+1, x+16, y+1, WHITE, 1.15)
            self.dot(x+14, y+8, 2, SEA)
            self.dot(x+7, y+8, 2, SEA)
        elif kind == "mac":
            self.box(x-21, y-15, 42, 27, NAVY, 3)
            self.box(x-18, y-12, 36, 20, PALE)
            self.line(x-27, y+14, x+27, y+14, NAVY, 3)
            self.label(x, y+1, "Mac", 8, TEAL, True, "center")
        elif kind in ("gateway", "switch", "adapter"):
            self.box(x-24, y-14, 48, 28, NAVY, 3)
            for i in range(4):
                self.box(x-19+10*i, y, 8, 9, WHITE, 1)
                self.dot(x-15+10*i, y+4.5, 2.4, TEAL)
                self.dot(x-15+10*i, y-7, 1.4, SEA)
        elif kind == "pump":
            self.box(x-14, y-20, 28, 40, NAVY, 2)
            self.box(x-10, y-16, 20, 9, SEA, 1)
            for pos in range(3):
                self.line(x-9, y+7+3*pos, x+9, y+7+3*pos, WHITE, .8)
        elif kind == "plug":
            self.box(x-25, y-9, 15, 18, SLATE, 1)
            self.box(x-10, y-12, 24, 24, NAVY, 3)
            self.line(x+14, y, x+29, y, TEAL, 4)
            self.box(x-22, y-6, 8, 3, WHITE)
            self.box(x-22, y+3, 8, 3, WHITE)
        else:
            self.box(x-26, y-16, 52, 32, NAVY, 4)
            self.box(x-21, y-10, 26, 13, SEA, 1)
            self.dot(x+15, y-3, 5, WHITE)
            self.dot(x+15, y-3, 2, SLATE)
            for pos in range(3):
                self.dot(x-17+8*pos, y+9, 1.7, WHITE)

    def route(self, sheet, bus):
        d = sheet.diagram
        middle, label, left, right = {
            "mac": ("mac", "Service Pro", "EMMY COM", "UDP 10134"),
            "nibe": ("gateway", "NibeGW", "RS-485", "UDP 9999"),
            "serial": ("adapter", "RS-232 adapter", "Native serial", "USB"),
            "lan": ("switch", "LAN switch", "Ethernet", "TCP 502"),
            "usb": ("plug", "Data cable", "Mini USB", "USB"),
            "rtu": ("adapter", "RS-485 adapter", "Modbus RTU", "USB"),
        }.get(d, ("gateway", "TCP gateway", "Modbus RTU", "TCP 502"))
        y = 178 if bus else 205
        for x, kind, title in ((115, "pump" if sheet.model.startswith(("NIBE", "CTC")) else "control", sheet.model),
                               (298, middle, label), (481, "ha", "Home Assistant")):
            self.symbol(x, y, kind)
            self.label(x, y+34, title, 9.2, INK, True, "center")
        for x, name in ((207, left), (390, right)):
            self.line(x-54, y+1, x+54, y+1, TEAL, 1.6)
            for end in (-54, 54):
                self.dot(x+end, y+1, 2.6, TEAL)
            self.label(x, y-7, name, 8.4, TEAL, True, "center")

    def wiring(self, sheet):
        mode = sheet.diagram
        bus = mode in ("legacy", "rtu", "a203", "s203", "c203", "nibe")
        self.box(39, 139, 517, 197, MIST, 8)
        self.route(sheet, bus)
        if not bus:
            notes = {
                "usb": ("USB serial device", "Example path inside Home Assistant", "/dev/ttyACM0"),
                "serial": ("Native NET interface", "Use an approved EIA-232 cable", "4800  /  8N1"),
                "mac": ("Example network", "Mac sender  192.0.2.10", "HA  192.0.2.20"),
                "lan": ("Example network", ("Heat pump" if sheet.slug == "ctc" else "Controller")
                        + "  192.0.2.10", "HA  192.0.2.20"),
            }
            title, first, last = notes[mode]
            self.box(57, 264, 481, 49, WHITE, 5)
            self.label(70, 282, title.upper(), 8.1, TEAL, True)
            self.label(70, 301, first, 10.1)
            self.label(523, 301, last, 10.1, INK, True, "right")
            return
        names = {
            "nibe": (("8   A", "A"), ("9   B", "B"), ("10   GND", "Signal GND")),
            "legacy": (("A   /   MA+", "Data +"), ("C   /   MC-", "Data -")),
            "a203": (("A1", "Data +"), ("B1", "Data -"), ("BG", "Cable shield")),
            "s203": (("3   A", "Data +"), ("6   B", "Data -"), ("5   BG", "Cable shield")),
        }.get(mode, (("22   A1", "Data +"), ("23   B1", "Data -"), ("21   BG", "Cable shield")))
        self.line(56, 224, 539, 224)
        self.label(60, 242, {"nibe": "PUMP  /  AA101-X10", "legacy": "CARD  /  DIN"}.get(
            mode, "CONTROLLER"), 8.4, SLATE, True)
        self.label(535, 242, {"nibe": "GATEWAY INTERFACE", "rtu": "ADAPTER / CABLE"}.get(
            mode, "GATEWAY / CABLE"), 8.4, SLATE, True, "right")
        for i, (pin, target) in enumerate(names):
            color = (TEAL, BLUE, SLATE)[i]
            y = 261+25*i if len(names) == 3 else 267+33*i
            self.box(58, y-10, 117, 20, WHITE, 4)
            self.box(420, y-10, 117, 20, WHITE, 4)
            self.label(69, y+3.4, pin, 10, INK, True)
            self.label(526, y+3.4, target, 10, INK, True, "right")
            if target == "Cable shield":
                self.c.setDash(4, 3)
            self.line(165, y, 430, y, color, 1.8)
            self.c.setDash()
            for x in (165, 430):
                self.dot(x, y, 5, color)
                self.dot(x, y, 2, WHITE)

    def sheet(self, sheet, index):
        self.c.bookmarkPage(sheet.slug)
        self.c.addOutlineEntry(sheet.model + " / " + sheet.route + " / " + sheet.version, sheet.slug)
        self.header(f"INSTALLATION     /     {sheet.route.upper()}")
        self.label(39, 93, sheet.model, 27, NAVY, True)
        self.label(39, 118, sheet.version, 11, TEAL, True)
        self.wiring(sheet)
        self.box(39, 351, 517, 67, "#FFF3E7", 6)
        self.label(53, 369, "CHECK BEFORE CONNECTING", 8.4, RUST, True)
        self.paragraph(53, 385, sheet.note, 489, 3, 9.5, 12.6)
        install = ("Unzip the release. Copy custom_components/open_hvac including drivers to "
                   "/config/custom_components/open_hvac. Restart Home Assistant.")
        steps = (("Prepare the connection", sheet.setup),
                 ("Install the integration", install),
                 ("Settings > Devices & services > Add integration > Open HVAC", sheet.configure),
                 ("Check the readings", sheet.verify))
        for i, (title, text) in enumerate(steps):
            y = (448, 525, 591, 693)[i]
            self.dot(51, y-4, 11.5, TEAL)
            self.label(51, y-.5, str(i+1), 9.6, WHITE, True, "center")
            self.label(74, y, title, 10.8, NAVY, True)
            self.paragraph(74, y+17, text, 481)
        if sheet.diagram == "mac":
            self.box(74, 656, 481, 19, NAVY, 3)
            self.label(81, 669, "python3 tools/service_pro/nibe/ha_relay.py 192.0.2.20 --port 10134", 9.1, WHITE)
        self.label(39, 770, "Terminal work requires a qualified installer. Isolate power and verify the exact board first.",
                   9.2, SLATE, True)
        self.footer(index, sheet.sources)
        self.c.showPage()

    def index(self):
        self.header("HOME ASSISTANT     /     INSTALLATION")
        self.label(39, 100, "Connect your controller", 29, NAVY, True)
        self.paragraph(39, 128, "Select a sheet below. Match the controller name, application version and connection. "
                       "Each sheet also works on its own at the installation site.", 508, 2, 11, 16)
        self.box(39, 167, 517, 81, PALE, 7)
        self.label(54, 188, "FIRST INSTALLATION", 9, TEAL, True)
        self.paragraph(54, 207, "Copy the complete open_hvac folder from the installation ZIP into "
                       "/config/custom_components/ and restart Home Assistant. Under Settings, open "
                       "Devices & services, choose Add integration and search for Open HVAC.", 487, 3, 10.1, 14)
        for x, title in ((40, "SHEET"), (94, "CONTROLLER"), (255, "CONNECTION"), (436, "APPLICATION")):
            self.label(x, 279, title, 8.6, SLATE, True)
        for n, s in enumerate(SHEETS, 1):
            y = 303 + 22*(n-1)
            self.line(39, y-16, 556, y-16)
            self.label(43, y, f"{n:02}", 10, TEAL, True)
            self.label(94, y, s.model, 10, INK, True)
            self.label(255, y, s.route, 9.2)
            version = s.version.split("  /")[0]
            text = version.split(" ")[1] if version.startswith("Application ") else version if (
                s.slug == "ctc") else {
                "legacy": "MODBUS-200", "nibe": "LOG.SET", "mac": "EMMY COM",
                "serial": "EIA-232", "lan": "Site map", "usb": "USB CDC",
            }[s.diagram]
            self.label(436, y, text, 9.2, SLATE)
            self.label(548, y, ">", 10, TEAL, True, "right")
            self.c.linkRect(s.model, s.slug, (39, H-y-6, 556, H-y+15), relative=0, thickness=0)
        self.box(39, 704, 517, 68, MIST, 6)
        self.label(54, 725, "COMMISSION IN MONITORING MODE", 9, TEAL, True)
        self.paragraph(54, 741, "Have a qualified installer isolate power before terminal work. The drawings show signal "
                       "paths. Check the physical layout in the unit manual. Compare readings with the panel "
                       "before enabling any setpoint changes.", 485, 3, 9.4, 12)
        self.footer(0, (("Open-HVAC project and source code", "https://github.com/artepe/Open-HVAC"),))
        self.c.showPage()


def render(sheets, index=False):
    output = BytesIO()
    c = Canvas(output, pagesize=A4, invariant=1, pageCompression=1)
    c.setAuthor("Open-HVAC")
    c.setTitle("Open HVAC installation guide" if index else sheets[0].model + " / " + sheets[0].route)
    page = Page(c)
    if index:
        page.index()
    for sheet in sheets:
        page.sheet(sheet, SHEETS.index(sheet)+1)
    c.save()
    return output.getvalue()


def documents():
    yield "Open-HVAC-Installation.pdf", render(SHEETS, index=True)
    for sheet in SHEETS:
        yield sheet.slug + ".pdf", render([sheet])


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[2] / "output/pdf"
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in documents():
        (folder / name).write_bytes(body)
