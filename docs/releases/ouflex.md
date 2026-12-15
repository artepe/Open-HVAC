# Ouman Ouflex · 1.0.0

Home Assistant integration for Ouman Ouflex controllers over Modbus TCP, and a Python client for the controller's native RPC protocol.

## What's included
- `custom_components/ouman_ouflex`: config flow, sensors, binary sensors, alarms, and number, select and switch controls.
- `tools/outool`: native ONC RPC client with property reads and checked scalar writes, and an offline reader for the engineering project stored on the controller.
- `docs/ouman/ouflex`: EK1 bench results, alarm bits, display notes and research status.

## Changes since 0.4.0
- Settings (Ounet point type 13) become number entities and selections (point type 12) become select entities when the map is imported from the controller over FTP, from Ounet XML or from CSV rows marked RW with limits.
- The FTP import uses the English point description when the controller has one, and falls back to Finnish.
- Refreshing the map from FTP keeps the write option as it was.
- Poll reads are no longer appended to the audit journal.

## Install
1. Unzip and copy `custom_components/ouman_ouflex` to `/config/custom_components/`, then restart Home Assistant.
2. **Settings → Devices & services → Add integration → Ouflex**. Enter the address, port 502 and the unit ID (9 on the tested EK1).
3. Import the map from the controller or paste a JSON, CSV or Ounet XML map.

Writes are on by default. Turn them off in the integration options for monitoring only. Tested on an Ouflex EK1 bench controller (device 2.3.3, platform 1.8.6).
