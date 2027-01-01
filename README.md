# Open-HVAC

[![Tests](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml/badge.svg)](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Open Open HVAC in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration)

Check heating, heat pumps and ventilation from one local workspace. **Service Desk** brings Ouman, Airfi and NIBE readings into Home Assistant. For a service visit without a live connection, compare saved Thermia, Daikin and Fidelix records in your browser.

**[Download the offline demo](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/Service-Desk.html)** · [Home Assistant ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-home-assistant-1.1.1.zip) · [Service Desk guide](docs/SERVICE_DESK.md) · [Control comparison](docs/CONTROL_COMPARISON.md)

Open the downloaded HTML file in a browser. Try a simulated fan change, check the next reading and choose **Service report** to save a text summary or print a PDF. No account, controller or installation is required.

**New on main** · Review a [three-brand sample visit](docs/SERVICE_DESK.md#replay-a-three-brand-visit) without hardware. Two Daikin alarms appear and clear between scans. Thermia loses a reading. Fidelix shows why an acknowledged alarm may still be active.

From the repository root with Python 3.10 or later, run the command below and open `Recorded-Visit.html`. This example uses only the Python standard library.

```sh
python3 -m tools.service_desk --example --out Recorded-Visit.html
```

[How to verify the results](docs/VALIDATION.md) · [Check an extracted package](docs/GETTING_STARTED.md#check-a-package-or-installed-integration) · [Build the project website](website/README.md) · [Contributors](#contributors)

![Open-HVAC Service Desk with four simulated controllers, a supply temperature trend and before-and-after readings](docs/service-desk.png)

## Install Open-HVAC

**[Open-HVAC Advanced 1.2.0 ZIP](https://github.com/artepe/Open-HVAC/releases/download/advanced-v1.2.0/open-hvac-advanced-1.2.0.zip)** · [SHA-256](https://github.com/artepe/Open-HVAC/releases/download/advanced-v1.2.0/open-hvac-advanced-1.2.0.zip.sha256) · [Installation and model guide](docs/ADVANCED.md) · [Asennus suomeksi](docs/ADVANCED_FI.md)

The experimental Advanced package includes Ouflex Studio, local service tools and an optional manual Home Assistant installation with controls on 12 of 17 connection profiles. Start the offline editor with `python3 advanced.py studio` in the extracted folder. The Advanced integration shares the `open_hvac` domain with Marketplace. Install only one edition in Home Assistant.

| I want to… | Start here |
| --- | --- |
| Connect a controller to Home Assistant | Check the [18 connection profiles in source](docs/HOME_ASSISTANT.md#select-a-connection), then [install from Marketplace or a ZIP](#home-assistant) |
| Compare saved records on a computer | [Offline Service Desk ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-service-desk-1.1.1.zip) · [Input formats](docs/SERVICE_DESK.md#open-saved-field-records) |
| See which settings I can change | [Control comparison](docs/CONTROL_COMPARISON.md) · [Supported controllers](#supported-controllers) |
| Try a heating panel without equipment | [Run the EH-203 demo](docs/GETTING_STARTED.md#3-try-the-eh-203-browser-display-without-hardware) |
| Inspect alarms or compare measurements | [Fidelix offline](#fidelix-fx-3000-c-offline) · [Daikin demo](#daikin-ewye-cz-experimental) · [Thermia recorder](#thermia-mega) |
| Work on an Ouflex project on a Mac | [Service Pro Studio](tools/service_pro/README.md) · [Simulator and compiler](docs/ouman/ouflex/compiler/README.md) |

[Installation guide](docs/GETTING_STARTED.md) · [All downloads](#downloads) · [Troubleshooting](docs/HOME_ASSISTANT.md#troubleshooting) · [Changelog](CHANGELOG.md)

## Home Assistant

**Lämpöässä 203GT in the 1.3.0 source build.** Use the [experimental read-only RS-232 profile](docs/HOME_ASSISTANT.md#lampoassa-203gt) for tank temperatures, compressor hot gas, run hours and both heating circuits. Published 1.2.0 and older packages lack this profile.

**USB discovery in the 1.3.0 source build.** Connect an Ouman EH-800, EH-800B, C203 1.5.4 or S203 16M 3.0.10 to the Home Assistant host. Review the detected controller under **Settings → Devices & services** and confirm to start monitoring. [How to build and use USB discovery](docs/HOME_ASSISTANT.md#usb-discovery)

**[Install Open HVAC from Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration)** on Home Assistant 2026.11 or later. Open the link as an administrator, connect GitHub if prompted and add the repository. Select **Install** and restart Home Assistant. [Setup and manual link instructions](docs/HOME_ASSISTANT.md#marketplace)

Use the [Marketplace release](https://github.com/artepe/open-hvac-marketplace/releases/latest) for updates. For a manual installation or the illustrated wiring guides, choose a ZIP below.

| Build | When to use it |
| --- | --- |
| [1.1.1 preview ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-home-assistant-1.1.1.zip) | Service Desk, Airfi Model 60, Ouflex A and optional controls on nine of the 17 profiles. Tested with simulated equipment. |
| [Home Assistant 1.0.1 ZIP](https://github.com/artepe/Open-HVAC/releases/download/home-assistant-v1.0.1/open-hvac-home-assistant-1.0.1.zip) | Ready to install for the [released profiles](docs/GETTING_STARTED.md). EH-800 and Ouflex monitoring is included. |
| [Build from main](docs/HOME_ASSISTANT.md#build-from-source) | Build locally to try changes since the latest package. |

1. Extract the ZIP. Copy the complete `custom_components/open_hvac` folder, including `drivers`, into your Home Assistant `custom_components` directory.
2. Restart Home Assistant and open **Settings → Devices & services → Add integration → Open HVAC**.
3. Choose the exact controller and connection. Start with monitoring. Compare two updates with the panel before enabling any controls.
4. With Marketplace or the preview installed, sign in as an administrator and open **Open HVAC** in the sidebar. Choose **Set baseline** to compare readings during the visit.

Existing EH-800 or Ouflex user? See the [migration guide](docs/MOVE_TO_OPEN_HVAC.md) before switching. Connect only one integration to each serial port or TCP unit.

> [!WARNING]
> A MODBUS-200 card can acknowledge alarms automatically during a read. Verify alarm delivery independently before connecting it. [Details and manufacturer reference](docs/HOME_ASSISTANT.md#ouman)

## Supported controllers

The table covers the current source. Some devices have several interfaces with different capabilities. The [Home Assistant profile table](docs/HOME_ASSISTANT.md#select-a-connection) lists exactly what each integration reads.

| Controller | Connection | Available tools and control limits |
| --- | --- | --- |
| [Airfi Model 60](tools/airfi/README.md) | Modbus TCP | Home Assistant monitoring and optional fan selector. Experimental motor presets are CLI only. |
| [Ouman EH-800 / EH-800B](#eh-800b) | Service Mini USB | Home Assistant measurements and 15 optional L1 settings |
| [Ouman Ouflex](#ouflex) | Modbus TCP, native RPC | Home Assistant mapped controls, RPC client and Studio |
| [Ouman Ouflex A](docs/ouman/ouflex/ouflex-a.md) | Modbus TCP | Home Assistant monitoring with device identification and a supplied application map. Application programming remains unverified. |
| [Ouman C203 and S203](#c203-and-s203) | Mini USB, C203 also over RTU | Home Assistant monitoring. Separate service tools can change settings. |
| [Ouman EH-201/V, EH-201/L, EH-203, A203, S203, C203](#modbus-setpoints-for-the-203-family-and-eh-201) | Modbus TCP or gateway | Home Assistant and Python setpoints for specific firmware versions |
| [Ouman EH-201/V](#eh-201v-native-serial) | RS-232 | Native monitoring and test frames |
| [Ouman EH-203](#eh-203-virtual-display) | RS-232 | Experimental Home Assistant monitoring and a separate browser panel with guarded writes |
| [Lämpöässä 203GT](docs/HOME_ASSISTANT.md#lampoassa-203gt) | Native RS-232 | Experimental monitoring in Home Assistant and the standalone native reader. Version byte 47 only. |
| [NIBE F1345](tools/service_pro/nibe/README.md) | USB service console on macOS | Service Pro diagnostics and settings. Home Assistant receives measurements from a relay. |
| [NIBE F1355](modules/nibe-f1355/README.md) | NibeGW / RS-485 | Home Assistant monitoring. Separate experimental settings tool and [USB research](modules/development/nibe-direct-usb/README.md). |
| [NIBE S1255 / F1355 Service Pro](tools/nibe_wifi/README.md) | Modbus TCP or NibeGW | Experimental dashboard, register search and logs. Demo and loopback tests only. |
| [Thermia Mega](#thermia-mega) | Modbus TCP | Alarm recorder and simulator. Experimental changes on Genesis 12. |
| [Daikin EWYE-CZ](#daikin-ewye-cz-experimental) | Modbus RTU or TCP | Read-only alarm recorder tested with simulated replies |
| [Fidelix FX-3000-C](#fidelix-fx-3000-c-offline) | Saved data | Offline alarm and measurement comparisons and register decoding |

## Downloads

Use the [controller download list](docs/GETTING_STARTED.md#controller-specific-downloads) or browse [all releases](https://github.com/artepe/Open-HVAC/releases). Select the named ZIP under **Assets**. The automatic GitHub source archive omits the generated Home Assistant drivers.

## Developer quick start

Run these commands in a macOS or Linux terminal with Git and Python 3.10 or later.

```sh
git clone https://github.com/artepe/Open-HVAC.git
cd Open-HVAC
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m ruff check .
.venv/bin/python -m pytest -q
.venv/bin/python tools/release/build_releases.py home-assistant
```

The tests use fixtures and simulators. See [Contributing](CONTRIBUTING.md) for the macOS and Home Assistant checks. To build all packages, omit `home-assistant`. Each ZIP in `dist/` includes a license and a [build manifest](CONTRIBUTING.md#identifying-a-local-build).

## EH-203 virtual display

Use the [browser panel](tools/eh203_panel/README.md) to view
heating and hot water readings, inspect and change supported settings, and export trends.
After the [developer setup](#developer-quick-start), try it without hardware from the repository root.

```sh
.venv/bin/python -m tools.eh203_panel --demo --open
```

Add `--wifi` on a Mac for a [one-hour phone display](tools/eh203_panel/README.md#phone-access).
Use only a trusted LAN. Sharing uses plain HTTP without a password and includes
enabled writes. Phone sharing is off by default. The Finnish emergency display
opens at `/` and the original English panel at `/en`.

For live data, replace `--demo` with `--port /dev/ttyUSB0` using your actual
RS-232 port. The controller must respond to read requests. The current source enables guarded setpoint changes by default; add `--read-only` to disable them. The 0.2.0 release instead requires `--allow-writes`.
Read the [EH-203 2.18 hardware report](docs/ouman/EH203_RS232.md) for
protocol details, bench results and limits, and the [2.16 transport follow-up](docs/ouman/eh203/2.16/transport-20261221.md) for additional addressing, timing and startup experiments.
The [22 December board measurements](docs/ouman/eh203/2.16/test-points-20261222.md) cover TTL and passive I²C observations.

![EH-203 emergency display in simulation mode](docs/ouman/eh203/emergency-demo.png)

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

The Finnish [emergency display](tools/eh203_panel/README.md) supports all 88 mapped settings on 2.16, three circuit modes, two relay overrides, simple heating schedules and clock sync. The Home Assistant RS-232 profile remains read-only. The [write status by block](docs/ouman/eh203/README.md#write-status-by-block) shows what is still open. On firmware 2.18 only the L1 room setpoint has been written.

## EH-800B

**New installation? Use [Open HVAC](#home-assistant).** On the current source branch it has the same measurements and settings and a setup dialog. The separate integration below gets fixes but no new features. See [how to move](docs/MOVE_TO_OPEN_HVAC.md).

**[EH-800B V3.1.3 bench results and firmware status](docs/ouman/eh800b/README.md)** · The December test verified changes and restoration for 120 numeric settings and all 18 display images over USB. Manual position 92 was followed by delayed movement in the reported position. Read the [valve notes](docs/PID_KNOWN_ISSUES.md) before making changes.

The [Advanced source tools](tools/eh800/README.md) let you edit a local L1 curve and weekly program, replay valve readings, edit B2 graphics and check a 33-file USB export. The L1 writer accepts one confirmed supply point. The controller executable was absent from the export.

The `ouman_eh800` integration polls the controller's measurements every 15 seconds and exposes 15 L1 settings (supply limits, PID, 5-point curve, summer shutoff, manual valve position, supply setpoint and fine adjustment) as number entities.

1. Copy [custom_components/ouman_eh800](custom_components/ouman_eh800) to `/config/custom_components/`.
2. Add the `sensor` and `number` platforms from [configuration.example.yaml](configuration.example.yaml) with your serial path.
3. Restart Home Assistant.

Read the [setup guide](docs/EH800B_USB.md) and the [PID and valve notes](docs/PID_KNOWN_ISSUES.md) before changing settings. The full USB command reference is in [EH800B_USB_PROTOCOL.md](docs/EH800B_USB_PROTOCOL.md).

> **Security:** a networked (Ethernet) EH-800 speaks unencrypted HTTP with weak authentication, so its credentials travel in cleartext and can also be read over USB. Never expose it to the internet; use a VPN or Home Assistant's secured remote access, a separate VLAN and non-default credentials. See [networked EH-800 security](docs/EH800B_USB.md#security--networked-eh-800). This USB integration does not put the controller on the network.

## Ouflex

**Ouflex A is still under investigation.** We verified Modbus identification and mapped reads on one controller. Open HVAC has not bypassed the controller’s access controls. Retrieving an editable project and installing an application without Ouflex BA Tool remain unverified. See the [Ouflex A monitoring guide](docs/ouman/ouflex/ouflex-a.md) for checks you can do from the panel.

The RPC client, compiler and application loader below target the **original Ouflex**.

**[Service Pro Studio 0.15.0 for Apple silicon](tools/service_pro/README.md#service-pro-studio-0150-for-apple-silicon)** opens a Finnish EH-203 emulator with synthetic readings. Try the keypad, heating curves and weekly programs without a controller. A real RS-232 connection requires selecting a port and starts read-only.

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

client = Client("192.0.2.10", unit=1)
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
website/             Finnish and English project site with the offline Service Desk demo
examples/            Home Assistant dashboard and automation examples
tests/               Unit tests with fixtures and simulators; no hardware needed
```

## Safety

These tools change settings on controllers that run real heating systems.

- Write down the current value before you change it. Most controllers store a write in flash at once. The Home Assistant integrations and the command-line tools have no undo.
- Use one program at a time on a serial or USB port, and one Modbus master on an RS-485 segment.
- Change PID values and valve settings in small steps and watch the supply temperature.
- If a write times out or the readback differs, read the value again before you retry.

## Contributors

Thank you to the people who shared their work on real controllers.

- [@kimmokantojarvi-recordly](https://github.com/kimmokantojarvi-recordly) shared a working patch and [verified readings on a Lämpöässä 203GT](https://github.com/artepe/Open-HVAC/issues/115). These checks made the read-only RS-232 profile possible.
- [@tumik](https://github.com/tumik) documented the NIBE F1226 service USB port in [nibe-service-usb](https://github.com/tumik/nibe-service-usb). We used that work as a reference for our F1345 and F1355 USB research.

[Contributor details and original reports](CONTRIBUTORS.md)

## Contributing

Reports from other controllers, firmware versions and connection types are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: see [SECURITY.md](SECURITY.md). Release history: [CHANGELOG.md](CHANGELOG.md). Maintainers build the release archives with `python tools/release/build_releases.py`, and the [repository for HACS](docs/releases/hacs.md) with `build_hacs.py`.

## License

Open-HVAC is an independent project. It is not affiliated with or endorsed by Ouman Oy, NIBE, Thermia, Daikin, Fidelix or Airfi.

Open-HVAC is available under the [MIT License](LICENSE).

Third-party materials and dependencies retain their respective licenses. Ouman Oy owns the device templates and manuals referenced here. The map generators download them from Ouman's public site. The Thermia register maps are based on manuals owned by Thermia AB. The NIBE F1355 [register table](modules/nibe-f1355/registers.json) comes from the [nibe](https://github.com/yozik04/nibe) project (LGPL-3.0).
