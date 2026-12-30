# Open-HVAC

[![Tests](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml/badge.svg)](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Local, open-source tools for reading and controlling Ouman heating controllers, NIBE F1345/F1355 and S1255 heat pumps, Thermia Mega heat pumps and Airfi Model 60 ventilation units. Keep the controller you already have and connect it to Home Assistant or your own scripts, over USB, Modbus or the controller's native protocol. No cloud service is involved.

Open-HVAC is an independent project. It is not affiliated with or endorsed by Ouman Oy, NIBE, Thermia, Daikin, Fidelix or Airfi.

## Install Open-HVAC

**New to Open-HVAC? [Start here: step-by-step installation guide](docs/GETTING_STARTED.md).**
If you are unsure what to do, use an AI assistant to guide you through installation; the guide includes a ready-to-copy prompt with your own controller and computer details.

- [Download Home Assistant integration (ZIP)](https://github.com/artepe/Open-HVAC/releases/download/home-assistant-v1.0.1/open-hvac-home-assistant-1.0.1.zip)
- [Download EH-203 browser display with demo (ZIP)](https://github.com/artepe/Open-HVAC/releases/download/eh203-panel-v0.2.0/open-hvac-eh203-panel-0.2.0.zip)
- [Choose another controller or find newer releases](https://github.com/artepe/Open-HVAC/releases)

## Home Assistant

The [Open HVAC integration](docs/HOME_ASSISTANT.md) covers the controllers below. The EH-203 virtual display runs separately from Home Assistant. Use its setup wizard to add a controller. On the current source branch it can also change settings of six Ouman Modbus TCP profiles, the EH-800, Ouflex and the Airfi fan level, after a value from the controller's own panel has matched a fresh reading. Monitoring-only profiles stay read-only. The separate EH-800 and Ouflex integrations keep working, and there is a guide for [moving to Open HVAC](docs/MOVE_TO_OPEN_HVAC.md).

Download the ready-made Home Assistant ZIP above for the released profiles. **For Airfi Model 60, [build the ZIP from the current source](docs/HOME_ASSISTANT.md#install).** The ZIP includes the shared drivers, the F1345 Mac relay and illustrated English instructions. Copy `custom_components/open_hvac` **from the ZIP** into `/config/custom_components/`, restart and select **Settings → Devices & services → Add integration → Open HVAC**.

## Supported controllers

| Controller | Connection | What you get | Writes |
| --- | --- | --- | --- |
| [EH-800B / EH-800](#eh-800b) | Service Mini-USB (CDC ACM) | Home Assistant integration: 28 measurements and 15 L1 settings | ✅ |
| [Ouflex](#ouflex) | Modbus TCP, native RPC | Home Assistant integration with config flow, Python RPC client | ✅ |
| [Ouflex A](docs/ouman/ouflex/ouflex-a.md) | Modbus TCP | Home Assistant monitoring with a pasted application map and device identification | Read only |
| [C203 1.5.4](#c203-and-s203) | Modbus RTU (USB–RS485 or ESP32-S3 bridge), COM5 Mini-USB | Service Pro view, command line, CSV/JSON export | ✅ |
| [S203 16M 3.0.10](#c203-and-s203) | Mini-USB service console | Command-line snapshot and setting changes | ✅ |
| [EH-201/V, EH-201/L, EH-203, A203, S203, C203](#modbus-setpoints-for-the-203-family-and-eh-201) | Modbus (MODBUS-200 for EH-20x) | Python register tables and setpoint writes | ✅ |
| [EH-201/V](#eh-201v-native-serial) | Native RS-232 | Python reader for identity, status and measurements | Reads only |
| [EH-203 virtual display](tools/eh203_panel/README.md) | Native RS-232 | [Native reader and Home Assistant monitoring](docs/ouman/EH203_RS232.md), browser panel, trends, settings, curves and schedules | Guarded setpoints (default on in current source; `--read-only` to opt out); demo simulator |
| [NIBE F1345](tools/service_pro/nibe/README.md) | USB service console (EMMY COM), macOS | Service Pro view: overview, compressors, settings, snapshots and register discovery | ✅ |
| [NIBE Service Pro](tools/nibe_wifi/README.md) | S1255 Modbus TCP or F1355 via NibeGW | Finnish macOS and browser dashboard, register search, change log and S1255 phone sharing over Tailscale | Experimental. Demo and loopback tests only. Live connections start read-only. |
| [NIBE F1355](modules/nibe-f1355/README.md) | NibeGW / RS485; separate USB research | Experimental reader, SCADA and settings tool; [USB hardware evidence](modules/development/nibe-direct-usb/README.md) | USB: selected setting verified; NibeGW: experimental |
| [Airfi Model 60](tools/airfi/README.md) | Modbus TCP | Home Assistant, local JSON snapshots, fan levels and alarms (application 3.02, map 2.5) | Optional fan selector. Single motor presets via CLI only (experimental). |
| [Thermia Mega](#thermia-mega) | Modbus TCP | Recorder that makes a page about each alarm, command line, simulated pump. Reading tested on two real pumps (Mega M and Mega S) | Experimental: 11 settings on Genesis 12. Heating curve changed on two real pumps |

Compare readings with the controller panel before using controls. Current source offers known controls during initial setup, with device verification; existing monitoring entries keep their permissions. For released Open HVAC 1.0.1, enable optional setpoint changes in **Configure** after checking the device. See the [installation and upgrade guide](docs/HOME_ASSISTANT.md) and [hardware test notes](docs/ouman/bench/README.md).

## Downloads

[Download ready-made packages](https://github.com/artepe/Open-HVAC/releases). Developers can build all current packages with `python tools/release/build_releases.py`. Each archive in `dist/` contains the [license](LICENSE).

| Package | Contents |
| --- | --- |
| `home-assistant` | Open HVAC integration, F1345 relay and illustrated installation guides |
| `eh800b` | EH-800B Home Assistant integration, protocol reference, examples |
| `ouflex` | Ouflex Home Assistant integration and RPC client |
| `c203` | C203 tools, Service Pro view and ESP32-S3 bridge firmware source |
| `s203` | S203 USB tool and point map |
| `modbus-203` | Modbus setpoints for EH-201, EH-203, A203, S203 and C203 |
| `eh201v` | EH-201/V native serial reader |
| `eh203-native` | EH-203 native RS-232 command-line reader |
| `eh203-panel` | [EH-203 virtual display](tools/eh203_panel/README.md) with an offline demo |
| `nibe-f1355` | Experimental NibeGW reader, settings tool, register tables and offline tests |

## Developer quick start

Python 3.10 or later and `pyserial` 3.5 are enough for the libraries and command-line tools.

```sh
git clone https://github.com/artepe/Open-HVAC.git
cd Open-HVAC
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The two standalone Ouman integrations below can also be installed directly from the source tree.

## EH-203 virtual display

Use the [browser panel](tools/eh203_panel/README.md) to view
heating and hot water readings, inspect and change supported settings, and export trends.
Try it without hardware from the repository root.

```sh
python -m pip install pyserial==3.5
python -m tools.eh203_panel --demo --open
```

For live data, replace `--demo` with `--port /dev/ttyUSB0` using your actual
RS-232 port. The controller must respond to read requests. The current source enables guarded setpoint changes by default; add `--read-only` to disable them. The 0.2.0 release instead requires `--allow-writes`.
Read the [EH-203 2.18 hardware report](docs/ouman/EH203_RS232.md) for
protocol details, bench results and limits, and the [2.16 transport follow-up](docs/ouman/eh203/2.16/transport-20261221.md) for additional addressing, timing and startup experiments.
The [22 December board measurements](docs/ouman/eh203/2.16/test-points-20261222.md) cover TTL and passive I²C observations.

![EH-203 virtual display with synthetic readings](docs/ouman/eh203/demo.png)

### EH-203 write tests on firmware 2.16

Writes over RS-232 were tested in December 2026 on one isolated EH-203, 2.16, build `Sep 16 10`. The [write report](docs/ouman/eh203/2.16/writes-20261227.md) has the method, every trial and the limits.

| Area | Result on that unit |
| --- | --- |
| Settings | All 88 fields of the [field map](docs/ouman/eh203/fields.csv) have been changed, read back twice and restored |
| Linked settings | 11 settings are stored in two blocks, and writing one copy changes the other ([list](docs/ouman/eh203/2.16/linked-bytes.csv)) |
| Modes, relay overrides, digital input roles, input routing | The tested codes were accepted and restored. Physical effects were not measured |
| Clock and weekday | Both can be set. The weekday is a separate counter, and the weekly schedules [follow it, not the date](docs/ouman/eh203/2.16/clock-schedules-20261227.md) |
| Weekly schedules | Night reductions and relay events written over RS-232 were carried out |
| DHW boost | **Do not write one.** It started, but [its "off" event did not end it](docs/ouman/eh203/2.16/clock-schedules-20261227.md#a-dhw-boost-did-not-end-at-its-off-event). No DHW sensor was in use |
| Relay schedule blocks | **Do not write them in normal use.** They kept 16 events apart, not 28. One write of 14 times was acknowledged, but stored differently, and it changed three other blocks |

The tests add no new controls. The browser panel changes 21 setpoints, and the Home Assistant RS-232 profile only reads. The [write status by block](docs/ouman/eh203/README.md#write-status-by-block) shows what is still open. On firmware 2.18 only the L1 room setpoint has been written.

## EH-800B

**New installation? Use [Open HVAC](#home-assistant).** On the current source branch it has the same measurements and settings and a setup dialog. The separate integration below gets fixes but no new features. See [how to move](docs/MOVE_TO_OPEN_HVAC.md).

The `ouman_eh800` integration polls the controller's measurements every 15 seconds and exposes 15 L1 settings (supply limits, PID, 5-point curve, summer shutoff, manual valve position, supply setpoint and fine adjustment) as number entities.

1. Copy [custom_components/ouman_eh800](custom_components/ouman_eh800) to `/config/custom_components/`.
2. Add the `sensor` and `number` platforms from [configuration.example.yaml](configuration.example.yaml) with your serial path.
3. Restart Home Assistant.

Read the [setup guide](docs/EH800B_USB.md) and the [PID and valve notes](docs/PID_KNOWN_ISSUES.md) before changing settings. The full USB command reference is in [EH800B_USB_PROTOCOL.md](docs/EH800B_USB_PROTOCOL.md).

> **Security:** a networked (Ethernet) EH-800 speaks unencrypted HTTP with weak authentication, so its credentials travel in cleartext and can also be read over USB. Never expose it to the internet; use a VPN or Home Assistant's secured remote access, a separate VLAN and non-default credentials. See [networked EH-800 security](docs/EH800B_USB.md#security--networked-eh-800). This USB integration does not put the controller on the network.

## Ouflex

**Ouflex A** has a [separate monitoring profile](docs/ouman/ouflex/ouflex-a.md) in the current source. Use the internal Modbus port and paste the map for the installed application. The RPC and application tools below target the original Ouflex.

[Ouflex Engineering Studio and Service Pro Studio for macOS](tools/service_pro/README.md) add a native diagram editor, local project versions, an offline simulator, read-only Ouflex monitoring and service views for C203/S203 USB, EH-800B and the EH-203 RS-232 virtual display with guarded writes. The [compatibility report](docs/ouman/ouflex/studio/README.md) covers the experimental Wine launcher.

**New installation? Use [Open HVAC](#home-assistant).** On the current source branch it reads the point map from the controller and has the same controls. The separate integration below gets fixes but no new features. See [how to move](docs/MOVE_TO_OPEN_HVAC.md).

The `ouman_ouflex` integration reads and writes an Ouflex controller over Modbus TCP.

1. Copy [custom_components/ouman_ouflex](custom_components/ouman_ouflex) to `/config/custom_components/` and restart Home Assistant.
2. Go to **Settings → Devices & services → Add integration → Ouflex**. Enter the address, port 502 and the unit ID. It belongs to the application loaded on the controller: 9 with EK1, 1 with the factory application.
3. Import the point map from the controller over FTP, or paste a JSON, CSV or Ounet XML map.

New installations from the current source select mapped controls by default. Verify the map, or clear the write access checkbox to monitor only. Existing installations retain their permissions; use **Ouflex write access** in the integration options to change them. Replacing the map disables writes. Measurements and alarms remain read-only. The laboratory commands `write`, `write-test` and `restore` require `--expect` with the current point value in engineering units.

The [RPC client](tools/outool/README.md) reads and writes controller properties over the native ONC RPC protocol, and decodes the engineering project stored on the controller. EK1 bench results, alarm bits and helper examples are in [docs/ouman/ouflex](docs/ouman/ouflex/README.md).

**Experimental:** the [application loader](docs/ouman/ouflex/loader/README.md) sends an application to a legacy Ouflex over the network, without the manufacturer's Ouflex Tool. On a test controller, EK1 with our own settings and one changed wire controlled three circuits with simulated sensors, also after a restart. It is not for a controller that heats a building. The [bench notes](docs/ouman/ouflex/README.md) include [the 29 December EK1 test](docs/ouman/ouflex/research/OMA-EK1-2026-12-29.md) and the additional startup it required.

The [Ouflex application compiler](docs/ouman/ouflex/compiler/README.md) builds internal graphs and can simulate [a three-circuit heating application](docs/ouman/ouflex/compiler/APPLICATION.md) on the Mac. The complete generated design has only run in simulation.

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

## Thermia Mega

[tools/thermia](tools/thermia/README.md) records a Thermia Mega heat pump over Modbus TCP and makes a page about each alarm, with the readings before and after it. It knows the registers of Genesis 10, 12, 14 and 17.1. Try it with the simulated pump, using two terminals:

```sh
python -m tools.thermia.simulator --alarm-after 60
python -m tools.thermia record 127.0.0.1 demo.sqlite --port 15020
```

Reading has been tested on two real pumps: a Mega M with Genesis 12.1, which answered at all 445 addresses, and a Mega S with Genesis 9.01. Changing settings is experimental. So far the heating curve has been changed on both pumps.

## Daikin EWYE-CZ (experimental)

The [read-only alarm recorder](tools/daikin/README.md) tracks two R454C circuits over Modbus RTU or TCP. It saves alarms, defrost and operating readings to CSV. Simulated replies only so far. Try it without hardware from the repository root:

```sh
python3 -m tools.daikin --demo
```

## Fidelix FX-3000-C (offline)

The [Fidelix list reader](tools/fidelix/README.md) counts active and unacknowledged alarms separately and compares displayed measurements and control modes. It works with locally recorded lists and prints aggregate counts only. Try the fictional example from the repository root.

```sh
python3 -m tools.fidelix --demo
```

The [offline Python helpers](tools/fidelix/README.md#saved-register-words) decode saved Modbus words and check whether a point returned to its original displayed value and control mode. They require no controller connection.

## Repository layout

```
custom_components/   Home Assistant integrations (open_hvac, ouman_eh800, ouman_ouflex)
ouman_203.py         Modbus tables and setpoint writes for EH-20x and the 203 family
ouman_native/        EH-201/V native serial reader
tools/outool/        Ouflex native RPC client and project decoder
tools/service_pro/   C203, S203 and NIBE F1345 Service Pro tools
tools/airfi/         Airfi Model 60 monitoring and optional fan control
tools/daikin/        Daikin EWYE-CZ alarm recorder (experimental)
tools/fidelix/       Offline Fidelix alarm summaries, register decoding and measurement checks
tools/thermia/       Thermia Mega recorder, alarm pages and experimental settings
modules/nibe-f1355/  Experimental F1355 NibeGW module
modules/development/nibe-direct-usb/  F1355 USB research status
docs/                Protocol references and bench results
examples/            Home Assistant dashboard and automation examples
tests/               Unit tests with fixtures and simulators; no hardware needed
```

## Safety

These tools change settings on controllers that run real heating systems.

- Write down the current value before you change it. Most controllers store a write in flash at once. The Home Assistant integrations and the command-line tools have no undo.
- Use one program at a time on a serial or USB port, and one Modbus master on an RS-485 segment.
- Change PID values and valve settings in small steps and watch the supply temperature.
- If a write times out or the readback differs, read the value again before you retry.

## Contributing

Reports from other controllers, firmware versions and connection types are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: see [SECURITY.md](SECURITY.md). Release history: [CHANGELOG.md](CHANGELOG.md). Maintainers build the release archives with `python tools/release/build_releases.py`, and the [repository for HACS](docs/releases/hacs.md) with `build_hacs.py`.

## License

Open-HVAC is available under the [MIT License](LICENSE).

Third-party materials and dependencies retain their respective licenses. Ouman Oy owns the device templates and manuals referenced here. The map generators download them from Ouman's public site. The Thermia register maps are based on manuals owned by Thermia AB. The NIBE F1355 [register table](modules/nibe-f1355/registers.json) comes from the [nibe](https://github.com/yozik04/nibe) project (LGPL-3.0).
