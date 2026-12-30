"""English installation sheets. Each connection has its own instructions."""
from dataclasses import dataclass

ROOT = "https://github.com/artepe/Open-HVAC/blob/main/"
C203 = ("Ouman C203 installation manual, pp. 4 and 6",
        "https://ouman.fi/documentbank/C203__deployment_instructions__en.pdf#page=6")
S203 = ("Ouman S203 user manual, p. 36", "https://ouman.fi/wp-content/uploads/2023/08/XM315H_S203_manual_ENG_v.3.0_.pdf#page=36")
A203 = ("Ouman A203 user manual, p. 36", "https://ouman.fi/wp-content/uploads/2022/06/XM1578C_A203_manual_ENG_v.1.0.5_v.2.0.2_hyperlinkit.pdf#page=36")
MODBUS = ("Ouman MODBUS-200 manual, pp. 2-5", "https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=4")
ALARMS = ("Alarm behaviour, p. 7", "https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7")
NATIVE = ("Ouman EH-201/V manual, p. 29", "https://ouman.fi/documentbank/EH-201V__manual__en.pdf#page=29")
F1355 = ("NIBE F1355 installer manual, p. 11", "https://installer.nibe.eu/download/18.7a0d4d117d0b32b7fde08/1637152118300/F1355%20Installer%20Manual.pdf#page=11")
MAP = ("Open-HVAC register profiles", ROOT + "ouman_203.py")


@dataclass(frozen=True)
class Sheet:
    slug: str
    model: str
    route: str
    version: str
    diagram: str
    setup: str
    configure: str
    verify: str
    note: str
    sources: tuple


SHEETS = []


def usb(model, version, slug, profile, check, source):
    SHEETS.append(Sheet(
        slug, "Ouman " + model, "Mini USB", version, "usb",
        "Use a data cable from the service Mini USB socket to the Home Assistant host. "
        "Pass the USB device through to the virtual machine or container if needed.",
        f"Select {profile}. Enter the device path shown inside Home Assistant, preferably "
        "/dev/serial/by-id/ followed by the actual adapter ID.",
        check,
        "Close Service Pro and other serial tools before setup. Use one reader per port. "
        "A charging-only cable will not create a serial device.",
        (source,)))


for name in ("EH-800", "EH-800B"):
    usb(name, "USB CDC ACM  /  28 measurements", name.lower() + "-usb",
        "EH-800 / EH-800B · USB",
        "Compare outdoor temperature and L1 supply with the panel. All 28 channels must "
        "arrive together. Changes to the 15 L1 settings stay off until you allow them.",
        ("Open-HVAC EH-800B USB bench notes", ROOT + "docs/EH800B_USB.md"))

for name, url in (("Ouflex", "https://ouman.fi/documentbank/Ouflex__manual__en.pdf"), ("Ouflex A", "https://ouman.fi/wp-content/uploads/2020/11/YM0008A_OUFLEX-A_User-manual_ENG.pdf")):
    SHEETS.append(Sheet(
        name.lower().replace(" ", "-"), "Ouman " + name, "Modbus TCP", "Ethernet  /  Internal registers", "lan",
        "Use the controller's Ethernet port on the same trusted LAN as Home Assistant. "
        "Check System settings > Network settings > Modbus TCP/IP. Confirm the internal register server is on.",
        ("Select Ouman Ouflex A. Enter the controller address, internal port and unit ID. "
         "Paste the Open-HVAC JSON map or Ounet XML for the installed application."
         if name == "Ouflex A" else
         "Select Ouman Ouflex. Enter the address, internal port and unit ID. "
         "Leave the map empty to read it from the controller, or paste one."),
        "Compare a temperature with the panel. Check the map's address base, scaling and application "
        "if a value looks wrong. The internal port is usually 502.",
        "Use the internal register port. Other ports can lead to external RTU devices. "
        + ("Monitoring only. The controller must identify itself as Ouman Ouflex A over Modbus."
           if name.endswith(" A") else "Unit 9 was used on the EK1 bench. Confirm the ID for your own controller."),
        (("Ouman " + name + " network settings, p. 8", url + "#page=8"),
         ("Open-HVAC map format", ROOT + "custom_components/ouman_ouflex/pointmap.py"))))

SHEETS.append(Sheet(
    "eh201v-native", "Ouman EH-201/V", "Native RS-232", "4800 baud  /  8N1  /  Read only", "serial",
    "Use the native EIA-232 interface with a verified EH-201/V cable and a USB-to-RS-232 adapter. "
    "Have the installer confirm the NET connector wiring for your board revision.",
    "Select EH-201/V · RS-232. Enter the serial device path as seen by Home Assistant. "
    "Close other tools using the same port. The reader checks the controller identity.",
    "Compare domestic hot water supply with the panel. Relays, digital inputs and sensor faults "
    "appear separately. An unused temperature input can be unavailable.",
    "This sheet applies to the native interface only. An installed MODBUS-200 card changes the "
    "function of terminals A and C. Use the Modbus sheet for that connection.",
    (NATIVE, ("Open-HVAC native reader", ROOT + "docs/releases/eh201v.md"))))

SHEETS.append(Sheet(
    "eh203-native", "Ouman EH-203", "Native RS-232", "4800 baud  /  8N1  /  Read only  /  Experimental", "serial",
    "Use the native EIA-232 port and a USB-to-RS-232 adapter with flow control off. "
    "Close all other serial applications before setup.",
    "Select EH-203 · RS-232 (experimental) and enter the serial path visible inside Home Assistant. "
    "The first read checks the controller identity.",
    "Compare firmware, outdoor, L1, L2 and hot water values with the panel. Valve commands do not "
    "measure physical position. Sensor fault markers cannot replace alarm monitoring.",
    "Follow the PC diagram on page 42. The B-D jumper appears in the modem diagram. An internal "
    "MODBUS-200 card needs a different profile. Confirm the board and cable before connecting.",
    (("Ouman EH-203 manual, p. 42", "https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=42"),)))

SHEETS.append(Sheet(
    "lampoassa-203gt", "Lämpöässä 203GT", "Native RS-232", "4800 baud  /  8N1  /  Read only  /  Experimental", "serial",
    "Use the controller's native RS-232 connection with a suitable USB-to-RS-232 adapter. "
    "Close other readers and check the local device path inside Home Assistant.",
    "Select Lämpöässä 203GT · RS-232 (experimental) and enter the serial path. "
    "The reader requires model 203T and version byte 47. The EH-203 profile is separate.",
    "Compare tank temperatures, hot gas and both run-hour counters with the panel. "
    "L1 and L2 are separate. Check whether L2 is used on your installation.",
    "One controller was reported. Compressor status is based on one observed stop. "
    "The inverted heater indication is unverified and disabled by default. Keep independent alarm monitoring.",
    (("203GT controller report #115", "https://github.com/artepe/Open-HVAC/issues/115"),)))

for model, version, points in (
    ("EH-201/V", "1.xx or 2.xx", "domestic hot water target"),
    ("EH-201/L", "1.xx or 2.xx", "H1 room temperature target"),
    ("EH-203", "1.22 or later in 1.x, or 2.x", "H1 and H2 targets, hot water target and live temperatures"),
):
    SHEETS.append(Sheet(
        model.lower().replace("/", "") + "-modbus", "Ouman " + model, "Modbus TCP via MODBUS-200",
        f"Controller firmware  /  {version}", "legacy",
        "Have the installer verify the internal MODBUS-200 card or external MODBUS-200-DIN. "
        "Set the TCP-to-RTU gateway to the interface's baud rate and framing. Check the DIP-switch address.",
        f"Select {model} · Modbus TCP. Enter the gateway address, TCP port (usually 502), "
        "unit ID and exact panel firmware. Wait for synchronization. Start in monitoring mode.",
        f"Compare the {points} with the panel. Verify alarm delivery independently. "
        "Optional controls require FC43 identification and a matching setpoint in Configure.",
        "The MODBUS-200 card acknowledges alarms automatically and can silence the local buzzer. "
        "Use A and C only with the internal card. Use MA+ and MC- on the DIN module. "
        "Never connect RS-485 to the bare RS-232 port.",
        (MODBUS, ALARMS, MAP)))

usb("C203", "Application 1.5.4  /  COM5 service console", "c203-154-usb", "C203 1.5.4 · Mini USB",
    "Compare the outdoor and H1 supply temperatures. Disabled circuits hide their temperatures. "
    "Setup stops if the controller does not identify as C203 application 1.5.4.",
    ("Open-HVAC C203 COM5 guide", ROOT + "tools/service_pro/c203/USB.md"))

SHEETS.append(Sheet(
    "c203-154-rtu", "Ouman C203", "Modbus RTU", "Application 1.5.4  /  COM2  /  9600 baud, 8N1", "rtu",
    "Use an isolated USB-to-RS-485 adapter with automatic direction control. Confirm the C203 "
    "COM2 settings and slave ID on the panel. The OpenHVAC ESP32-S3 USB bridge is also supported.",
    "Select C203 1.5.4 · Modbus RTU. Enter the serial device path and unit ID (factory default 10). "
    "Tick the bridge option only for the OpenHVAC bridge running firmware 20261215.4.",
    "Compare outdoor temperature and H1 supply with the panel. The profile reads signed, two-word "
    "temperatures. Check the version and unit ID if the values are implausible.",
    "Use one master and a twisted pair. Match the data polarity. Check for a 120-ohm termination "
    "resistor at each physical end. Connect the cable shield to BG on the controller.",
    (C203, ("Open-HVAC RTU guide", ROOT + "tools/service_pro/c203/README.md"))))

usb("S203 16M", "Application 3.0.10  /  Service console", "s203-3010-usb", "S203 16M 3.0.10 · Mini USB",
    "Check the outdoor reading, H1 supply and hot water target. Inactive circuits are hidden. "
    "The reader requires the S203 16M identity and application 3.0.10.",
    ("Open-HVAC S203 USB guide", ROOT + "tools/service_pro/s203/USB.md"))

for model, version, source, diagram in (
    ("A203", "2.0.2", A203, "a203"),
    ("C203", "3.0.10", C203, "c203"),
    ("S203", "3.0.10", S203, "s203"),
):
    SHEETS.append(Sheet(
        model.lower() + "-tcp", "Ouman " + model, "Modbus TCP", f"Application {version}  /  TCP-to-RTU gateway",
        diagram,
        "Use a gateway that translates Modbus TCP to RTU. Match the controller's baud rate, parity, "
        "stop bits and slave address. If you already have a compatible TCP server, skip the RS-485 wiring.",
        f"Select {model} {version} · Modbus TCP. Enter the gateway or server IP, TCP port (usually 502), "
        f"actual unit ID and application {version}. In Configure, verify the panel before enabling changes.",
        "Compare outdoor temperature, H1 supply and both room targets with the panel. "
        + ("Do not use the 1.5.4 profile. It uses different register widths." if model == "C203" else
           "Check the map version and gateway protocol if valid replies give implausible values."),
        "Use one RTU master and a twisted pair. Verify a 120-ohm termination resistor at each physical end. "
        "Follow the manual for shield termination at BG. Match polarity by signal, since adapter lettering varies.",
        (source, MAP)))

SHEETS.append(Sheet(
    "nibe-f1345", "NIBE F1345", "Service Pro relay", "EMMY COM  /  macOS  /  UDP 10134", "mac",
    "Connect the display to the Mac. In OpenHVAC Service Pro NIBE, wait for the USB countdown, then "
    "open the F1345 session. Keep the existing session open and synchronize both computers' clocks.",
    "Select F1345 · Service Pro (macOS). Enter the Mac's IPv4 address and local UDP port 10134. "
    "On the Mac, run the command below from the extracted ZIP folder. Replace the example with the HA address.",
    "Keep the relay running. Check Telemetry and outdoor temperature BT1. New readings arrive every 20 seconds. "
    "If the relay stops, readings expire after about a minute.",
    "Use the existing session only. Reopening the USB device on each poll can stall the display. "
    "Use UDP only on a trusted LAN. For a different app path see README.md.",
    (("Open-HVAC F1345 session and installation", ROOT + "tools/service_pro/nibe/README.md"),)))

SHEETS.append(Sheet(
    "nibe-f1355", "NIBE F1355", "NibeGW", "Accessory bus  /  LOG.SET  /  UDP 9999  /  Experimental", "nibe",
    "Use a separately powered, compatible NibeGW. Have the installer confirm the accessory bus and MODBUS 40 "
    "configuration. Verify one gateway acknowledges the pump and forwards LOG.SET to HA's IPv4 address.",
    "Select F1355 · NibeGW. Enter the gateway IPv4 address and local UDP port 9999. Wait for the product "
    "frame. Only accept readings without identification after verifying the model on the pump display.",
    "Check Telemetry and compare BT1 with the display. Only registers in the active LOG.SET appear. "
    "Save the original selection before changing it. Keep UDP traffic on a trusted LAN.",
    "AA101-X10 terminal 7 carries 12 V. Leave it unused for this separately powered gateway. "
    "Do not use the pump cascade terminals 1-6. A missing MODBUS 40 responder can trigger an alarm.",
    (F1355, ("Open-HVAC gateway guide", ROOT + "modules/nibe-f1355/README.md"))))

SHEETS.append(Sheet(
    "airfi-model-60", "Airfi Model 60", "Modbus TCP", "Application 3.02  /  Map 2.5", "lan",
    "Connect the Ethernet port to a trusted local network. Check the unit address, model and "
    "firmware. Use a single polling client.",
    "Select Airfi Model 60. Enter the local address, TCP port (normally 502) and unit ID "
    "(normally 1). Start in monitoring mode.",
    "Compare outdoor air and supply air readings with the panel. Enable fan level changes "
    "only after verifying the displayed fan level. Check the next update for overrides.",
    "The controller can reselect its own level. Do not send repeated commands to compete "
    "with automatic control. Keep the port local. Preset percentages do not measure airflow.",
    (("Airfi register map 2.5", "https://shop.airfi.fi/wp-content/uploads/2020/06/Airfi-Modbus-Rekisterikartta-v.-2.5.pdf"),
     ("Airfi support notes", ROOT + "tools/airfi/README.md"))))
