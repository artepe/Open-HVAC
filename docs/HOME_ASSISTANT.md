# Open HVAC for Home Assistant

One local integration with 16 connection profiles for Ouman controllers and NIBE and CTC heat pumps. Known Ouman TCP setpoint controls are selected by default in current source, subject to verification. No setting writes are made during setup. Existing release ZIPs are unchanged.

In the ZIP, open **guides/Open-HVAC-Installation.pdf** for a clickable index of 18 illustrated English instructions. The same folder has one printable sheet per model and connection. Use a qualified installer for terminal work. Check the original wiring diagram for your board before connecting anything.

## Install

**New user?** Download the ready-made [Home Assistant ZIP](https://github.com/artepe/Open-HVAC/releases/download/home-assistant-v1.0.1/open-hvac-home-assistant-1.0.1.zip) and follow the [beginner installation guide](https://github.com/artepe/Open-HVAC/blob/main/docs/GETTING_STARTED.md). If you are unsure about any step, use the AI prompt in that guide to get instructions for your own installation.

1. Unzip the **Home Assistant** archive. Copy the complete `custom_components/open_hvac` folder, including `drivers`, to `/config/custom_components/open_hvac`. Leave the separate tools folder on your computer.
2. Restart Home Assistant. Open **Settings → Devices & services → Add integration → Open HVAC**.
3. Pick the exact model, application version and connection. Add one entry per device. A serial port or UDP listening port can only be used by one entry.
4. Open the device and compare its readings with the panel. Wait for a second update. Missing measurements appear as unavailable. NIBE entries initially show just a telemetry indicator.

Building from a Git checkout requires Python 3.10+ and Git. Install `requirements-dev.txt` in a virtual environment. Run `python3 tools/release/build_releases.py home-assistant` and install the ZIP from `dist/`. The builder includes the same protocol modules used by the command line tools. **Copying just the source directory from Git omits those drivers.**

## Select a connection

| Controller | Connection | Measurements |
| --- | --- | --- |
| EH-800 / EH-800B | Mini USB | 28 indexed measurements including digital input |
| Ouflex / Ouflex A | Modbus TCP | Up to 256 points in a normalized Open-HVAC JSON map |
| EH-201/V | Native RS-232 | Temperatures, valve, digital inputs, relays and sensor faults |
| EH-203 | Native RS-232 (experimental) | Firmware, temperatures, actuator commands, targets, curves, digital inputs and sensor fault markers. Read only. |
| C203 1.5.4 | Mini USB or Modbus RTU (9600 8N1) | Temperatures, targets and active circuits |
| S203 16M 3.0.10 | Mini USB | Temperatures, targets and active circuits |
| A203 2.0.2, C203 3.0.10, S203 3.0.10 | Modbus TCP or TCP-to-RTU gateway | Six measurements and two room targets |
| EH-201/V, EH-201/L, EH-203 | MODBUS-200 plus TCP-to-RTU gateway | Hot water target (V), H1 target (L), or EH-203 measurements, raw status and three targets |
| NIBE F1345 | EMMY COM → Mac → UDP 10134 | Up to 32 measurements and settings from the Service Pro session |
| NIBE F1355 | NibeGW → UDP 9999 | Recognized LOG.SET values from a 47-point profile |
| CTC heat pump (display with three ports) | Modbus TCP (experimental) | The readings that the display uses, alarms and information texts, and up to 32 settings |

## Ouman

Use a stable serial path such as `/dev/serial/by-id/…` visible **inside Home Assistant**. Close other tools using that port. For C203 and S203, the USB identity and application must match. C203 1.5.4 RTU uses a USB–RS485 adapter or the OpenHVAC ESP32-S3 bridge with firmware 20261215.4. Use only one Modbus master on the segment. Choose the correct unit ID on the panel.

Select **Ouman EH-203 · RS-232 (experimental)** for the direct port. It uses 4800 8N1 with flow control off. It stops on an invalid identity. Verify all readings and curve coordinates on the panel. A missing value or a sensor fault marker does not establish alarm status. See the EH-203 native guide in the ZIP.

For TCP enter the controller or gateway address and port, normally 502. Match the panel firmware exactly. For EH-201 use the displayed 1.xx or 2.xx version. EH-203 requires a supported version from 1.22 or 2.x.

**MODBUS-200 alarm warning.** The card automatically acknowledges alarms when updating registers 254 and 255. This can silence the controller's local alarm even in monitoring mode. Verify alarm delivery independently before commissioning. See [Ouman's manual, page 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7).

**Setpoint controls.** All six TCP setpoint profiles in the current source select known controls by default during setup, but require verification before enabling them. Existing entries retain their current permissions; version 1.0.1 and earlier require enabling controls under **Open HVAC → Configure** after setup. Check the model, version and unit ID on the controller, then enter the requested setpoint in °C from that panel. The value must match a fresh device reading. A203, C203 and S203 rely on your model and version check. EH models also require the gateway to pass [FC43 identification](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=24). If identification fails, leave changes off. Clear **Enable changes** and save to return to monitoring.

Only documented setpoints become number entities. Each change checks limits and the previous reading, writes at most once and checks readback. Inspect the panel after a failed change. Check your automations after switching between sensor and number entities.

For Ouflex, paste the normalized JSON map with schema_version 1, identity and points. Use a map for your own application. For FTP import or mapped controls use the separate **Ouman Ouflex** integration. For EH-800 property controls keep the separate **ouman_eh800** YAML integration. Never run two integrations against the same serial port. Ouman readings refresh every 30 seconds.

## NIBE

Use a trusted local network. These UDP feeds are unencrypted and unauthenticated. Restrict traffic to the chosen sender. Never expose the port to the internet or use these readings as a safety interlock. The integration receives only from the configured IPv4 address. A valid packet creates the matching entities. Each reading expires independently after 60 seconds, checked every five seconds.

**F1345.** Use the OpenHVAC Service Pro NIBE app with the matching register map on macOS. Open a working F1345 session first. Keep both clocks synchronized. In the unzipped folder run the command below on the Mac, replacing the example HA address. Adjust `--app` and `--data` for a non-default installation.

```sh
python3 tools/service_pro/nibe/ha_relay.py 192.0.2.20 --port 10134
```

Set the sender in HA to the Mac's IPv4 address. Keep the relay running. It reads the existing session every 20 seconds. F1345 readings expire 60 seconds after the relay timestamp. Duplicate and older readings for each register are ignored, as are packets more than five seconds ahead of Home Assistant. The relay never opens or closes the USB device or changes a setting. Stop with Ctrl+C. See the [Service Pro instructions](https://github.com/artepe/Open-HVAC/tree/main/tools/service_pro/nibe) for the application build and USB session limitations.

**F1355.** Configure an existing NibeGW to send LOG.SET frames to HA's IPv4 address and UDP port. Set the sender in HA to the gateway address. Wait for product information. Only enable the model override after checking F1355 on the display. A different product identity invalidates the readings. The supplied LOG.SET under `modules/nibe-f1355` is an optional example. See the [gateway guide](https://github.com/artepe/Open-HVAC/tree/main/modules/nibe-f1355). This path is experimental.

## CTC

This profile is newer than the 1.0.1 ZIP. Until the next release, build the ZIP from a Git checkout as described under [Install](#install). The profile follows CTC's own document but has not been tested on a real heat pump yet. Please [report](https://github.com/artepe/Open-HVAC/blob/main/tools/ctc/README.md#report-your-heat-pump) how it works on yours.

1. Connect the Ethernet port (port 2) of the display to your local network. Only displays with three ports have Modbus TCP.
2. On the display, set **Web** to **Yes** in **Installer → Define → Communication**, and **Ethernet** to **Modbus TCP** in **Installer → Define → Remote Control**.
3. Select **CTC heat pump · Modbus TCP (experimental)** and enter the IP address. The port is 502 and the unit ID is 1 by default. **Installer → Settings → Communication → BMS** shows them.

Only the readings that your installation uses appear. Names that begin with **Heating 1** belong to heating system 1. **Alarm** turns on with any active alarm, and **Alarms** and **Information** list the codes with their names. Readings refresh every 30 seconds.

**Changing settings** is experimental and off at first. To turn it on, open **Configure**, choose **Enable changes** and enter the curve inclination of heating system 1 from the display. The settings then become number and select entities: hot water mode and temperature, extra hot water, vacation, and for each heating system the program, room temperature, heating curve, heating limit and night reductions. Each change is checked against the limits of the heat pump, sent once and read back.

CTC warns that frequent changes can break the controller, since its memory lasts a limited number of writes. The integration makes at most 10 changes in 24 hours, counted since Home Assistant started. Do not let an automation change these settings all the time.

## Troubleshooting

- Missing integration in the picker: verify the folder contains `manifest.json` and `drivers/ouman_203.py`. Check for an extra directory level, then restart.
- Failed Ouman setup: check the application version, serial permissions, unit ID and the selected transport. An RTU adapter is different from a protocol-converting TCP gateway.
- Failed CTC setup: check the IP address, and that **Web** and **Ethernet** are set on the display as described above.
- Telemetry off: verify the destination port, sender address and host networking. Stop other listeners on the same UDP port. After restarting HA the listener waits for fresh packets.

The integration has been exercised with simulated controllers. Commission each physical installation against its own manual and panel.
