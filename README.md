# Open-HVAC

[![Tests](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml/badge.svg)](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue.svg)](LICENSE)

Local, source-available tools for reading and controlling Ouman heating controllers and NIBE F1345/F1355 heat pumps. Keep the controller you already have and connect it to Home Assistant or your own scripts, over USB, Modbus or the controller's native protocol. No cloud service is involved.

Open-HVAC is an independent project. It is not affiliated with or endorsed by Ouman Oy or NIBE.

## Home Assistant

The [Open HVAC integration](docs/HOME_ASSISTANT.md) covers every controller listed below. Use its setup wizard to add a controller. Monitoring is the default. Six Modbus TCP profiles offer optional setpoint controls. Existing EH-800 and Ouflex installations can keep using their separate integrations.

After installing the development requirements, run `python tools/release/build_releases.py home-assistant`. The ZIP in `dist/` contains the complete integration, the F1345 Mac relay and an illustrated English guide for each connection. Copy `custom_components/open_hvac` **from the ZIP** into `/config/custom_components/`, restart and select **Settings → Devices & services → Add integration → Open HVAC**. The build step includes the shared drivers.

## Supported controllers

| Controller | Connection | What you get | Writes |
| --- | --- | --- | --- |
| [EH-800B / EH-800](#eh-800b) | Service Mini-USB (CDC ACM) | Home Assistant integration: 28 measurements and 15 L1 settings | ✅ |
| [Ouflex](#ouflex) | Modbus TCP, native RPC | Home Assistant integration with config flow, Python RPC client | ✅ |
| [C203 1.5.4](#c203-and-s203) | Modbus RTU (USB–RS485 or ESP32-S3 bridge), COM5 Mini-USB | Service Pro view, command line, CSV/JSON export | ✅ |
| [S203 16M 3.0.10](#c203-and-s203) | Mini-USB service console | Command-line snapshot and setting changes | ✅ |
| [EH-201/V, EH-201/L, EH-203, A203, S203, C203](#modbus-setpoints-for-the-203-family-and-eh-201) | Modbus (MODBUS-200 for EH-20x) | Python register tables and setpoint writes | ✅ |
| [EH-201/V](#eh-201v-native-serial) | Native RS-232 | Python reader for identity, status and measurements | Reads only |
| [EH-203](docs/ouman/EH203_RS232.md) | Native RS-232 (experimental) | Python reader and Home Assistant monitoring profile | Reads only |
| [NIBE F1345](tools/service_pro/nibe/README.md) | USB service console (EMMY COM), macOS | Service Pro view: overview, compressors, settings, snapshots and register discovery | ✅ |
| [NIBE F1355](modules/nibe-f1355/README.md) | NibeGW / RS485; separate USB research | Experimental reader, SCADA and settings tool; [USB hardware evidence](modules/development/nibe-direct-usb/README.md) | USB: selected setting verified; NibeGW: experimental |

Start with monitoring and compare the readings with the controller panel. For Open HVAC 1.0.1, enable optional setpoint changes in **Configure** after checking the device, including when upgrading from 1.0.0. See the [installation and upgrade guide](docs/HOME_ASSISTANT.md) and [hardware test notes](docs/ouman/bench/README.md).

## Downloads

Published packages are on the [Releases page](https://github.com/artepe/Open-HVAC/releases). For the experimental EH-203 native reader, build the current checkout with `python tools/release/build_releases.py eh203-native`.

| Release | Contents |
| --- | --- |
| `eh800b-v1.0.0` | EH-800B Home Assistant integration, protocol reference, examples |
| `ouflex-v1.0.0` | Ouflex Home Assistant integration and RPC client |
| `c203-v1.0.0` | C203 tools, Service Pro view, ESP32-S3 bridge firmware image |
| `s203-v1.0.0` | S203 USB tool and point map |
| `modbus-203-v1.0.0` | Modbus setpoints for EH-201, EH-203, A203, S203 and C203 |
| `eh201v-v1.0.0` | EH-201/V native serial reader |

## Quick start

Python 3.10 or later and `pyserial` 3.5 are enough for the libraries and command-line tools.

```sh
git clone https://github.com/artepe/Open-HVAC.git
cd Open-HVAC
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The two standalone Ouman integrations below can also be installed directly from the source tree.

## EH-800B

The `ouman_eh800` integration polls the controller's measurements every 15 seconds and exposes 15 L1 settings (supply limits, PID, 5-point curve, summer shutoff, manual valve position, supply setpoint and fine adjustment) as number entities.

1. Copy [custom_components/ouman_eh800](custom_components/ouman_eh800) to `/config/custom_components/`.
2. Add the `sensor` and `number` platforms from [configuration.example.yaml](configuration.example.yaml) with your serial path.
3. Restart Home Assistant.

Read the [setup guide](docs/EH800B_USB.md) and the [PID and valve notes](docs/PID_KNOWN_ISSUES.md) before changing settings. The full USB command reference is in [EH800B_USB_PROTOCOL.md](docs/EH800B_USB_PROTOCOL.md).

## Ouflex

The `ouman_ouflex` integration reads and writes an Ouflex controller over Modbus TCP.

1. Copy [custom_components/ouman_ouflex](custom_components/ouman_ouflex) to `/config/custom_components/` and restart Home Assistant.
2. Go to **Settings → Devices & services → Add integration → Ouflex**. Enter the address, port 502 and the unit ID (9 on the tested EK1).
3. Import the point map from the controller over FTP, or paste a JSON, CSV or Ounet XML map.

Monitoring is the default. Verify the map and enable **Ouflex write access** in the integration options to expose settings as numbers and selections as select entities. Replacing the map disables writes. Measurements and alarms remain read-only. The laboratory commands `write`, `write-test` and `restore` require `--expect` with the current point value in engineering units.

The [RPC client](tools/outool/README.md) reads and writes controller properties over the native ONC RPC protocol, and decodes the engineering project stored on the controller. EK1 bench results, alarm bits and helper examples are in [docs/ouman/ouflex](docs/ouman/ouflex/README.md).

## C203 and S203

Both controllers run the Ouflex C platform and share a text service console on the Mini-USB port.

- **C203 1.5.4** · [Modbus RTU guide](tools/service_pro/c203/README.md) · [COM5 USB guide](tools/service_pro/c203/USB.md). Reads all 764 mapped points. 360 settings and selections can be changed from Python or from the optional macOS Service Pro view. Includes firmware for an ESP32-S3 USB–RS485 bridge.
- **S203 16M 3.0.10** · [USB guide](tools/service_pro/s203/USB.md). Reads all 640 mapped points and changes settings with `s203_usb.py set`.

The point maps are generated from Ouman's public Ounet and Modbus device templates for the exact application version. A different application version needs its own map.

## Modbus setpoints for the 203 family and EH-201

**MODBUS-200 alarm warning.** The card automatically acknowledges alarms and can silence the local buzzer. Verify alarm delivery independently. EH-201 and EH-203 controls require a gateway that passes device identification. See the [alarm notes](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7) and [FC43 identity fields](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=24).

[ouman_203.py](ouman_203.py) holds register tables and a `write_setting` function. Bring your own Modbus client, or use the one in `custom_components/ouman_ouflex/modbus.py`.

| Model | Settings | Reference |
| --- | --- | --- |
| EH-201/V | `dhw_target` | [MODBUS-200](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf), address 172 |
| EH-201/L | `l1_room_target` | MODBUS-200, address 143 |
| EH-203 | `l1_room_target`, `l2_room_target`, `dhw_target` | MODBUS-200, addresses 143, 148 and 172 |
| A203 | `l1_room_target`, `l2_room_target` | [2.0.2 table](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/A203/v202/A203_2.0.2_Modbus_fi-FI.pdf), entries 818 and 905 |
| S203 | `l1_room_target`, `l2_room_target` | [3.0.10 table](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/S203%2016MBModbus_FI.pdf), entries 793 and 713 |
| C203 | `l1_room_target`, `l2_room_target` | [3.0.10 table](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v3010/C203_3.0.10_Modbus_fi.pdf), entries 585 and 751 |

```python
from custom_components.ouman_ouflex.modbus import Client
from ouman_203 import settings, write_setting

client = Client("192.168.1.50", unit=1)
print(settings("EH-203", "2.18c"))
write_setting(client, "EH-203", "2.18c", "l1_room_target", 21.5, expected=21.0)
```

`expected` is the value currently shown on the panel. The write stops if the controller reports something else, skips unchanged values and reads the result back. EH-203 needs a MODBUS-200 interface or an equivalent gateway; its native serial port does not speak Modbus. Monitoring-only profiles are available with `eh203_profile(firmware)`.

## EH-201/V native serial

[ouman_native](ouman_native) reads an EH-201/V over its RS-232 port at 4800 baud, 8N1: identity, status and selected measurements, as captured in the [test frames](tests/fixtures/ouman_eh201v/frames.json). The native write frame is not known yet, so change EH-201 settings over MODBUS-200 as shown above.

## EH-203 native serial

The [native EH-203 reader](docs/ouman/EH203_RS232.md) and Home Assistant profile use RS-232 at 4800 8N1. The 2.18 bench record includes a separate L1 room setting trial and automatic restoration. Monitoring exposes no controls.

## Repository layout

```
custom_components/   Home Assistant integrations (open_hvac, ouman_eh800, ouman_ouflex)
ouman_203.py         Modbus tables and setpoint writes for EH-20x and the 203 family
ouman_native/        EH-201/V and EH-203 native serial readers
tools/outool/        Ouflex native RPC client and project decoder
tools/service_pro/   C203, S203 and NIBE F1345 Service Pro tools
modules/nibe-f1355/  Experimental F1355 NibeGW module
modules/development/nibe-direct-usb/  F1355 USB research status
docs/                Protocol references and bench results
examples/            Home Assistant dashboard and automation examples
tests/               Unit tests with fixtures and simulators; no hardware needed
```

## Safety

These tools change settings on controllers that run real heating systems.

- Write down the current value before you change it. Most controllers store a write in flash at once, and there is no undo.
- Use one program at a time on a serial or USB port, and one Modbus master on an RS-485 segment.
- Change PID values and valve settings in small steps and watch the supply temperature.
- If a write times out or the readback differs, read the value again before you retry.

## Contributing

Reports from other controllers, firmware versions and connection types are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: see [SECURITY.md](SECURITY.md). Release history: [CHANGELOG.md](CHANGELOG.md). Maintainers build the release archives with `python tools/release/build_releases.py`.

## License

The current version of OpenHVAC is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE) (SPDX: `PolyForm-Noncommercial-1.0.0`). Personal, hobby and other permitted uses are allowed under the license. Commercial use outside the permitted purposes, including paid customer installations and commercial monitoring services, requires a separate license from the copyright holder. For commercial licensing inquiries, contact [Petteri Arte](https://github.com/artepe).

Previously released MIT-licensed versions remain subject to their original license. Third-party materials and dependencies remain subject to their respective licenses. Ouman device templates and manuals referenced here belong to Ouman Oy and are not redistributed; the map generators download them from Ouman's public site.
