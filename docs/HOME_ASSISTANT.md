# Open HVAC for Home Assistant

One local integration with 18 connection profiles for Ouman controllers, Lämpöässä and NIBE heat pumps and Airfi ventilation units. It measures and, if you allow it, changes settings. A value from the controller's own panel must first match a fresh reading. No setting writes are made during setup. This page describes the current source. Release 1.0.1 supports monitoring only for the EH-800 and Ouflex and lacks the dedicated Airfi and Ouflex A profiles.

In the ZIP, open **guides/Open-HVAC-Installation.pdf** for a clickable index of 19 illustrated English instructions. The same folder has one printable sheet per model and connection. Use a qualified installer for terminal work. Check the original wiring diagram for your board before connecting anything.

The standard edition allows changes on 9 profiles. The separate [Advanced manual installation](ADVANCED.md#home-assistant) adds H1 and H2 room targets on C203 1.5.4 USB and RTU and S203 16M 3.0.10 USB. It uses the same integration domain. Follow the [Advanced guide](ADVANCED.md) when switching editions.

## Install

### Marketplace

[![Open Open HVAC in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration)

Home Assistant 2026.11 and later can install the integration, Service Desk and all the required drivers together. Back up your configuration first. If you previously installed Open HVAC by hand, Marketplace manages the same `custom_components/open_hvac` folder. Keep a single copy.

1. As an administrator, [open the Marketplace entry](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration). Connect GitHub if prompted. You can also open **Settings → Marketplace → Add from link**, enter `https://github.com/artepe/open-hvac-marketplace` and select **Integration**.
2. Select **Install**, then restart Home Assistant.
3. [Add Open HVAC](https://my.home-assistant.io/redirect/config_flow_start/?domain=open_hvac), or use **Settings → Devices & services → Add integration → Open HVAC**. Select the [exact model, firmware and connection](#select-a-connection). Reuse existing entries after an upgrade.
4. Start with monitoring. Clear any preselected permission to change settings. Compare two updates with the controller before enabling controls. Review the [MODBUS-200 alarm warning](#ouman) before connecting that card.

Marketplace provides updates. Keep GitHub connected for updates to repositories added from a link. The illustrated PDF guides, F1345 Mac relay and offline demo are available in the manual ZIP.

### Manual ZIP

For Service Desk, Airfi Model 60 and Ouflex A, download the [Home Assistant 1.1.1 preview ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-home-assistant-1.1.1.zip) or build from source. The [earlier 1.0.1 ZIP](https://github.com/artepe/Open-HVAC/releases/download/home-assistant-v1.0.1/open-hvac-home-assistant-1.0.1.zip) has a smaller set of profiles. Follow the [beginner installation guide](GETTING_STARTED.md). Back up your configuration before upgrading.

1. Unzip the **Home Assistant** archive. Copy the complete `custom_components/open_hvac` folder, including `drivers`, to `/config/custom_components/open_hvac`. Leave the separate tools folder on your computer.
2. Restart Home Assistant. Check [USB discovery](#usb-discovery) first for supported Ouman units. For manual setup, open **Settings → Devices & services → Add integration → Open HVAC**.
3. Pick the exact model, application version and connection. Add one entry per device. A serial port or UDP listening port can only be used by one entry.
4. Open the device and compare its readings with the panel. Wait for a second update. Missing measurements appear as unavailable. NIBE entries initially show just a telemetry indicator.

### USB discovery

Available in the **1.3.0 source builds** of Open HVAC and Advanced. [Build the ZIP](#build-from-source) and install the complete integration first. Earlier release ZIPs use manual setup.

1. Make the USB port visible to Home Assistant itself. Pass it through to the container or VM if needed. Stop other serial tools and any separate EH-800 integration using the port.
2. Connect the controller. [Home Assistant USB discovery](https://www.home-assistant.io/integrations/usb/) must be enabled. If your system only scans at startup, restart Home Assistant with the cable connected.
3. In **Settings → Devices & services**, open the discovered Ouman device. Check the model, application version and port. The channel and setting counts describe the selected profile. Some circuits may be inactive.
4. Confirm to read the measurements and add the device for monitoring. No setting changes are sent. Compare the readings with the panel. Enable supported controls separately through **Configure** if needed.

| USB controller | How discovery identifies it | If the port changes |
| --- | --- | --- |
| EH-800 / EH-800B | Reads the model, version and eight-digit controller number with `DEVINFO`. Stores a digest of the number. | A newly discovered entry follows the same unit only when its model and version also match. Its entity IDs and permissions stay the same. |
| C203 1.5.4 / S203 16M 3.0.10 | Reads object 1, properties 28 and 12 on the shared Mini USB interface. | USB serial numbers can repeat. The entry uses the physical socket path when available, otherwise the local serial device. Recheck the connection after moving or replacing equipment. |

Keep existing manual entries. Discovery skips ports already configured in Open HVAC, including aliases. Automatic relocation applies to entries created by USB discovery. If you change firmware or replace a controller, disable changes and verify the identity again before using controls. Two identical C203 or S203 units at the same socket cannot be distinguished reliably.

If no device appears, check the USB connection, serial permissions and model. You can still [select a connection](#select-a-connection) manually. Generic serial adapters, Modbus RTU, TCP and UDP connections use manual setup.

### Open Service Desk

With Marketplace or the 1.1.1 preview, sign in as an administrator and choose **Open HVAC** in the Home Assistant sidebar. Use **Set baseline** before servicing, then **Changed** to see differences. The [Service Desk guide](SERVICE_DESK.md) describes the one-time preview, trends, connection status and summary export. Open **Service-Desk.html** from the ZIP on your computer to try the same controls on synthetic data.

### Build from source

Use Git and Python 3.10 or later on a computer outside Home Assistant. The builder includes the shared drivers and installation sheets. Copying the source folder alone leaves out the drivers.

```sh
git clone https://github.com/artepe/Open-HVAC.git
cd Open-HVAC
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python tools/release/build_releases.py home-assistant
```

On Windows use `py -3` for `python3` and `.venv\Scripts\python.exe` for `.venv/bin/python`. Extract the Home Assistant ZIP in `dist/` and follow steps 1 to 4 above. A local build can have the same filename as a released archive. The [build manifest](../CONTRIBUTING.md#identifying-a-local-build) identifies the source revision.

## Select a connection

| Controller | Connection | Measurements |
| --- | --- | --- |
| EH-800 / EH-800B | Mini USB | 28 indexed measurements including digital input, and 15 L1 settings |
| Ouflex | Modbus TCP | Up to 256 measurements, alarms and settings. Read the map from the controller or paste it |
| [Ouflex A](ouman/ouflex/ouflex-a.md) | Modbus TCP | Monitoring only. Paste the installed application's JSON or Ounet XML map. Up to 256 points |
| EH-201/V | Native RS-232 | Temperatures, valve, digital inputs, relays and sensor faults |
| EH-203 | Native RS-232 (experimental) | Firmware, temperatures, actuator commands, targets, curves, digital inputs and sensor fault markers. Read only. |
| Lämpöässä 203GT | Native RS-232 (experimental) | Read-only L1 and L2, tank top and bottom, hot gas, run hours, relays and experimental status indications |
| C203 1.5.4 | Mini USB or Modbus RTU (9600 8N1) | Temperatures, targets and active circuits |
| S203 16M 3.0.10 | Mini USB | Temperatures, targets and active circuits |
| A203 2.0.2, C203 3.0.10, S203 3.0.10 | Modbus TCP or TCP-to-RTU gateway | Six measurements and two room targets |
| EH-201/V, EH-201/L, EH-203 | MODBUS-200 plus TCP-to-RTU gateway | Hot water target (V), H1 target (L), or EH-203 measurements, raw status and three targets |
| Airfi Model 60 | Modbus TCP | Four temperatures, target, humidity, alarms, bypass settings and fan presets. Optional level selector |
| NIBE F1345 | EMMY COM → Mac → UDP 10134 | Up to 32 measurements and settings from the Service Pro session |
| NIBE F1355 | NibeGW → UDP 9999 | Recognized LOG.SET values from a 47-point profile |

## Ouman

**Ouflex A.** Select the dedicated monitoring profile. Use the internal register port and paste the application's map. The controller must report Ouman and Ouflex A through Modbus identification. In **Configure**, choose points or replace the map. This profile has no write option or FTP import. Existing entries keep their original profile. See the [Ouflex A guide](ouman/ouflex/ouflex-a.md).

Use a stable serial path such as `/dev/serial/by-id/…` visible **inside Home Assistant**. Close other tools using that port. For C203 and S203, the USB identity and application must match. C203 1.5.4 RTU uses a USB–RS485 adapter or the OpenHVAC ESP32-S3 bridge with firmware 20261215.4. Use only one Modbus master on the segment. Choose the correct unit ID on the panel.

Select **Ouman EH-203 · RS-232 (experimental)** for the direct port. It uses 4800 8N1 with flow control off. It stops on an invalid identity. This profile only reads. The [write tests on firmware 2.16](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/eh203/2.16/writes-20261227.md) added no controls to it. Verify all readings and curve coordinates on the panel. A missing value or a sensor fault marker does not establish alarm status. See the [EH-203 native guide](ouman/EH203_RS232.md).

For TCP enter the controller or gateway address and port, normally 502. Match the panel firmware exactly. For EH-201 use the displayed 1.xx or 2.xx version. EH-203 requires a supported version from 1.22 or 2.x.

**MODBUS-200 alarm warning.** The card automatically acknowledges alarms when updating registers 254 and 255. This can silence the controller's local alarm even in monitoring mode. Verify alarm delivery independently before commissioning. See [Ouman's manual, page 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7).

**Changes to settings.** The six Ouman Modbus TCP setpoint profiles, the EH-800 and Ouflex support setting changes. Airfi has an optional fan level selector. Manual setup asks for permission, and **Open HVAC → Configure** changes it later. Check the model, version and address on the controller, pick a setting and enter the value that the controller's own panel shows for it. The value must match a fresh reading. The box is ticked in advance for the six Ouman setpoint profiles and clear for Airfi, the EH-800 and Ouflex, but nothing is allowed before the value matches. A203, C203 and S203 rely on your model and version check. EH models also require the gateway to pass [FC43 identification](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=24). If identification fails, leave changes off. Clear the box and save to return to monitoring. Existing entries keep their permissions.

Only documented settings can be changed. Each change checks limits and the previous reading, writes at most once and checks readback. Inspect the panel after a failed change. When you allow changes, the settings become number, select or switch entities and their sensors are removed. The opposite happens when you turn changes off. Check your automations after that. Ouman readings refresh every 30 seconds. Never run two integrations against the same serial port.

**EH-800.** The 15 L1 settings are the supply limits, PID, five curve points, summer shutoff, manual valve position, rate limit, supply setpoint and fine adjustment. Each takes about a second to read, so they are read every five minutes and are unavailable for about 15 seconds after a start. **Every change is saved to the controller's flash at once and there is no undo.** Write down the current value first. The manual valve position moves the real valve when the controller is in manual mode, so do not drive it from an automation. See the [PID and valve notes](https://github.com/artepe/Open-HVAC/blob/main/docs/PID_KNOWN_ISSUES.md).

**Ouflex.** Leave the point map empty and the integration reads it from the controller over FTP. That needs the controller's IPv4 address on your own network. You can also paste an Open-HVAC JSON map or the Ounet XML description of your own application. **After the application on the controller has been changed or restored, make a new map.** The description stored on the controller can still be [for the old application](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/ouflex/research/STATUS-2026-12-22.md#warning-the-point-description-can-be-out-of-date). The integration stops when at least five registers and more than a quarter of the map do not exist. It cannot notice every difference, so compare several values with the panel before you allow changes. Numeric settings with limits become numbers and selections become lists. If your selected points only offer switches or lists as controls, match the panel state using the numeric code shown next to the setting (for example, enter 0 for Off). Leave changes disabled if you cannot verify the state. Measurements, alarms and points with a manual mode stay read-only. In **Configure** you can choose which points to show, read the map again or paste another one. A new map turns changes off. Each change is logged in `.storage/open_hvac_….jsonl` in the configuration folder before it is sent.

**Do you use the separate `ouman_eh800` or `ouman_ouflex` integration?** See [how to move](MOVE_TO_OPEN_HVAC.md).

## Lampoassa 203GT

Choose **Lämpöässä 203GT · RS-232 (experimental)** in the 1.3.0 source build.
It is also read-only in Advanced. Older published packages do not include it.
Use the serial port visible to Home Assistant, preferably a stable path under
`/dev/serial/by-id/`. Use an RS-232 adapter with the correct cable for the
controller. Settings are 4800 baud, 8N1, no flow control. Close other readers.
The first request checks for `203T` with version byte 47 (displayed as `0.47`).
A different identity stops the reader. The standard EH-203 profile remains separate.

Compare the following readings with your own display before relying on them.

- Tank top, tank bottom and compressor hot gas in °C. Both heating circuits
  are retained. The second circuit may be unused. A missing sensor or an
  ambiguous zero on optional inputs yields an unavailable temperature.
- Compressor and electric heater run time in hours. These are unsigned
  16-bit counters. Counter rollover and resets have not been tested.
- Compressor running follows relay 2. Only one stop was observed. The active-low
  heater indication is inferred from relay 1 and disabled by default. Both
  original relay bits remain available. Neither indication proves that a load
  is energized. Do not use these indications for control or safety decisions.

This profile is based on [one community report](https://github.com/artepe/Open-HVAC/issues/115).
Ground loop temperatures and alarm history are outside its scope. It sends
no writes. The integration was tested with simulated replies.

## Airfi Model 60

Use Marketplace, the 1.1.1 preview or a source build. Choose **Airfi Model 60** and enter the unit address, port (normally 502) and unit ID (normally 1). Confirm the model on the nameplate. The driver checks for hardware 1.50, application 3.02 and map 2.5. These version numbers alone cannot identify the model.

Monitoring is the default. To enable the fan level selector, verify the level shown on the panel against a fresh reading during setup or in Configure. Settings are applied once. If another controller selects a different level the next poll shows it. Avoid repeated write automations. Commissioning values are sensors in Home Assistant. See the [Airfi guide](../tools/airfi/README.md) for limitations and the separate command line tool.

## NIBE

Use a trusted local network. These UDP feeds are unencrypted and unauthenticated. Restrict traffic to the chosen sender. Never expose the port to the internet or use these readings as a safety interlock. The integration receives only from the configured IPv4 address. A valid packet creates the matching entities. Each reading expires independently after 60 seconds, checked every five seconds.

**F1345.** Use the OpenHVAC Service Pro NIBE app with the matching register map on macOS. Open a working F1345 session first. Keep both clocks synchronized. In the unzipped folder run the command below on the Mac, replacing the example HA address. Adjust `--app` and `--data` for a non-default installation.

```sh
python3 tools/service_pro/nibe/ha_relay.py 192.0.2.20 --port 10134
```

Set the sender in HA to the Mac's IPv4 address. Keep the relay running. It reads the existing session every 20 seconds. F1345 readings expire 60 seconds after the relay timestamp. Duplicate and older readings for each register are ignored, as are packets more than five seconds ahead of Home Assistant. The relay never opens or closes the USB device or changes a setting. Stop with Ctrl+C. See the [Service Pro instructions](https://github.com/artepe/Open-HVAC/tree/main/tools/service_pro/nibe) for the application build and USB session limitations.

**F1355.** Configure an existing NibeGW to send LOG.SET frames to HA's IPv4 address and UDP port. Set the sender in HA to the gateway address. Wait for product information. Only enable the model override after checking F1355 on the display. A different product identity invalidates the readings. The supplied LOG.SET under `modules/nibe-f1355` is an optional example. See the [gateway guide](https://github.com/artepe/Open-HVAC/tree/main/modules/nibe-f1355). This path is experimental.

### EH-203 experimental diagnostics

The native profile exposes individual sensor fault markers on the five monitored
temperatures. **Trend message hint in sample (experimental)** is a binary
diagnostic. On means a successful reply matched the PC application's status
test during this sample. Off means no match, even if a sensor is faulty.
It cannot establish alarm state, silence, acknowledgement or queue depth.
Do not use it as an alarm notification or safety interlock. No extra reads
are made. See the [evidence](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/eh203/alarms.md).

## Troubleshooting

- Missing integration in the picker: verify the folder contains `manifest.json` and `drivers/ouman_203.py`. Check for an extra directory level, then restart.
- Failed Ouman setup: check the application version, serial permissions, unit ID and the selected transport. An RTU adapter is different from a protocol-converting TCP gateway.
- If the Ouflex map fails to load, paste the application map. The original Ouflex also supports automatic FTP import using a local IPv4 address. For Ouflex A, check the internal port and device identification.
- To report a problem, choose **Download diagnostics** from the integration menu. Open HVAC reports missing readings as counts and omits the point map, point identifiers, host, device path and raw errors. The standalone Ouflex integration also reports only counts and status flags. Check the complete Home Assistant report for private system details before sharing it.
- Telemetry off: verify the destination port, sender address and host networking. Stop other listeners on the same UDP port. After restarting HA the listener waits for fresh packets.

The integration has been exercised with simulated controllers. Commission each physical installation against its own manual and panel.
