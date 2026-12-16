# Open HVAC for Home Assistant

One local integration with 14 connection profiles for Ouman controllers and NIBE heat pumps. Start with monitoring. No controller writes are made during setup.

In the ZIP, open **guides/Open-HVAC-Installation.pdf** for a clickable index of 16 illustrated English instructions. The same folder has one printable sheet per model and connection. Use a qualified installer for terminal work. Check the original wiring diagram for your board before connecting anything.

## Install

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
| C203 1.5.4 | Mini USB or Modbus RTU (9600 8N1) | Temperatures, targets and active circuits |
| S203 16M 3.0.10 | Mini USB | Temperatures, targets and active circuits |
| A203 2.0.2, C203 3.0.10, S203 3.0.10 | Modbus TCP or TCP-to-RTU gateway | Six measurements and two room targets |
| EH-201/V, EH-201/L, EH-203 | MODBUS-200 plus TCP-to-RTU gateway | Hot water target (V), H1 target (L), or EH-203 measurements, raw status and three targets |
| NIBE F1345 | EMMY COM → Mac → UDP 10134 | Up to 32 measurements and settings from the Service Pro session |
| NIBE F1355 | NibeGW → UDP 9999 | Recognized LOG.SET values from a 47-point profile |

## Ouman

Use a stable serial path such as `/dev/serial/by-id/…` visible **inside Home Assistant**. Close other tools using that port. For C203 and S203, the USB identity and application must match. C203 1.5.4 RTU uses a USB–RS485 adapter or the OpenHVAC ESP32-S3 bridge with firmware 20261215.4. Use only one Modbus master on the segment. Choose the correct unit ID on the panel.

For TCP enter the controller or gateway address and port, normally 502. Match the panel firmware exactly. For EH-201 use the displayed 1.xx or 2.xx version. EH-203 requires a supported version from 1.22 or 2.x. The TCP profile cannot automatically verify the physical controller. Keep **Enable changes** off until identity and values have been checked. If enabled, only documented setpoints become number entities. Each change checks limits and the previous reading, writes at most once and checks readback. Inspect the panel after a failed change.

For Ouflex, paste the normalized JSON map with schema_version 1, identity and points. Use a map for your own application. For FTP import or mapped controls use the separate **Ouman Ouflex** integration. For EH-800 property controls keep the separate **ouman_eh800** YAML integration. Never run two integrations against the same serial port. Ouman readings refresh every 30 seconds.

## NIBE

Use a trusted local network. These UDP feeds are unencrypted and unauthenticated. Restrict traffic to the chosen sender. Never expose the port to the internet or use these readings as a safety interlock. The integration receives only from the configured IPv4 address. A valid packet creates the matching entities. Each reading expires independently after 60 seconds, checked every five seconds.

**F1345.** Use the OpenHVAC Service Pro NIBE app with the matching register map on macOS. Open a working F1345 session first. Keep both clocks synchronized. In the unzipped folder run the command below on the Mac, replacing the example HA address. Adjust `--app` and `--data` for a non-default installation.

```sh
python3 tools/service_pro/nibe/ha_relay.py 192.0.2.20 --port 10134
```

Set the sender in HA to the Mac's IPv4 address. Keep the relay running. It reads the existing session every 20 seconds. It never opens or closes the USB device or changes a setting. Stop with Ctrl+C. See the [Service Pro instructions](https://github.com/artepe/Open-HVAC/tree/main/tools/service_pro/nibe) for the application build and USB session limitations.

**F1355.** Configure an existing NibeGW to send LOG.SET frames to HA's IPv4 address and UDP port. Set the sender in HA to the gateway address. Wait for product information. Only enable the model override after checking F1355 on the display. A different product identity invalidates the readings. The supplied LOG.SET under `modules/nibe-f1355` is an optional example. See the [gateway guide](https://github.com/artepe/Open-HVAC/tree/main/modules/nibe-f1355). This path is experimental.

## Troubleshooting

- Missing integration in the picker: verify the folder contains `manifest.json` and `drivers/ouman_203.py`. Check for an extra directory level, then restart.
- Failed Ouman setup: check the application version, serial permissions, unit ID and the selected transport. An RTU adapter is different from a protocol-converting TCP gateway.
- Telemetry off: verify the destination port, sender address and host networking. Stop other listeners on the same UDP port. After restarting HA the listener waits for fresh packets.

The integration has been exercised with simulated controllers. Commission each physical installation against its own manual and panel.
