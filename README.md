# OpenHVAC

Local HVAC monitoring, diagnostics and selected control for Home Assistant.

OpenHVAC is an independent open-source project for heat pumps, heating controllers, ventilation and building automation. It uses local interfaces where available. OpenLVI Bridge (`openlvi`) is the experimental multi-vendor integration; the legacy Ouman and Mango integrations remain separately installable.

[Hardware evidence](#hardware-verified-development) | [Downloads](#download-modules) | [Research](research/README.md) | [Contributing](CONTRIBUTING.md)

## Device support at a glance

Only the hardware observations and available versions listed below are claimed. Physical testing on one unit is not certification of a device family. Development branches are not released integrations.

## Hardware-tested release

| Model | Interface | Tested scope | Installation |
|---|---|---|---|
| Ouman EH-800B | USB CDC ACM | Legacy v0.1.2 on one controller; indexed measurements and selected property operations. Not all channels decoded. PID and manual valve writes are hazardous and lack automatic rollback. | [Release and limitations](docs/STABLE_RELEASE_v0.1.2.md), [USB service-port research](docs/OUMAN_EH800B_USB_RESEARCH.md), [pinned branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/stable/v0.1.2) |

## Hardware-verified development

These are documented physical observations reported by the project operator. They do not establish full driver acceptance, long-term reliability or compatibility with other models.

| Model / tested version | Interface | Physical evidence | Not established / delivery |
|---|---|---|---|
| Ouman EH-201/V, 1.28 (15 Oct 2007) | Native RS232, 4800 8N1 | 256 IDs surveyed, 58 responded with data, 198 rejected. Identity, selected read routes, reported valve position (30%), status and sensor fault marker. HA Core 2026.12.1 macOS test with 17 entities and Service Pro read session reported. | Development branch; no verified writes, full settings map, physical comparison of valid temperature sensors or HAOS deployment. [Report and fixtures](https://github.com/artepe/Open-HVACBridge-homeassistant/blob/feature/ouman-eh201v-native/research/ouman-eh201v/ouman_eh201v_research.md) |
| NIBE F1355-28, display 9445R7 | Direct EMMY COM / USB CDC ACM | Identity, selected RI reads, S1 curve register 47007 changed 6 to 7, read back and restored to 6. | Unreleased driver; general writes, RS485 and HAOS acceptance unverified. [Evidence](modules/development/nibe-direct-usb/README.md) |
| Thermia Genesis | Modbus TCP | Selected field reads; separate collector reported 445/445 responding addresses in one Genesis 12 inventory. | Standalone diagnostic tool available; semantics and firmware-specific compatibility incomplete, no general physical write acceptance. [Evidence](modules/development/thermia-genesis/README.md) |
| Mango Energy R290, captured Tuya profile | Local Tuya 3.5 | Selected device-profile operations and writes reported on physical equipment. | Device-specific beta; most of 770 routes not physically verified. [Scope and limitations](docs/MANGO_TUYA_LOCAL.md) |
| Ouman Ouflex, device 2.3.3, application 1.1.2 | Modbus TCP | Earlier hardware summary reports 240/240 point reads and 24/24 calendar block reads. No writes or LCD comparison in that run. Separate operator-reported numeric write/readback observations are recorded in issue 34. | Experimental branches; application-specific map required, no general write, renaming or HA acceptance claim. [Physical summary](https://github.com/artepe/Open-HVACBridge-homeassistant/blob/feature/issue-34-ouflex-tool/docs/ouman/ouflex/research/hardware-summary.json), [issue 34 limitations](https://github.com/artepe/Open-HVACBridge-homeassistant/blob/feature/issue-34-ouflex-tool/docs/ouman/ouflex/research/ISSUE34.md) |

## What works today

Use the legacy Ouman release for the tested EH-800B installation. Mango is a device-specific beta. Thermia standalone diagnostics provide a read-only experimental tool. Other downloadable examples and the OpenLVI core remain experimental. A hardware observation, automated test, or a responding address alone is not proof of a fully supported integration.

## Research

All unverified device compatibility, experimental profiles and unfinished features are indexed under [Research](research/README.md), including Ouman EH-201/L, EH-202, EH-203, EH-800, A203, S203, C203, H23, S105, FLEX, Swegon, Grundfos and other candidates. The index distinguishes documented interfaces, offline tests and remaining hardware work.

## Development modules

See the [development index](modules/development/README.md) for branch links and release acceptance requirements. The Service Pro desktop companion remains in development. It is not a prerequisite for Home Assistant.

## Download modules

Choose the module that matches your equipment. Download branches are generated from main; select Code, Download ZIP. Back up your HA configuration before installing.

| Module | Status | Download / instructions |
|---|---|---|
| Ouman EH-800B legacy | Hardware-tested v0.1.2, one controller | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/ouman-eh800b-legacy) |
| Mango Tuya Local VILP | Device-specific beta; partial physical evidence | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/mango-tuya-local) |
| Thermia Genesis Diagnostics | Standalone read-only; TCP read evidence, register profile experimental | [Module guide](modules/thermia-genesis/README.md) |

### Experimental downloads

These packages are available for development and controlled testing. They are not hardware-verified releases.

| Module | Download / instructions |
|---|---|
| OpenLVI Bridge Core | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/openlvi-bridge), [guide](docs/OPENLVI_BRIDGE.md) |
| CO2 ventilation blueprints | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/co2-blueprints) |
| OpenLVI SCADA | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/scada-dashboard), [guide](docs/OPENLVI_EXTENSIONS.md) |
| ESP32-S3 Ouman demo | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/esp32-s3-ouman-demo), [guide](esp32_s3/README.md) |
| Jäspi Tehowatti dry contact | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/jaspi-tehowatti-contact), [guide](docs/JASPI_TEHOWATTI.md) |
| Roth Touchline PL monitor | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/roth-touchline-pl-contact-monitor), [guide](docs/ROTH_TOUCHLINE_PL.md) |
| DEVIreg 330 setback | [ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/devireg330-price-setback), [guide](docs/DANFOSS_MCX_DEVIREG330.md) |

[Distribution catalog](modules/catalog.json) | [Download guide and checksums](docs/DOWNLOADS.md) | [Releases](https://github.com/artepe/Open-HVACBridge-homeassistant/releases) | [Package workflow](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/module-packages.yml)

The download branches are not individual HACS repositories. A single HACS-installable core is not currently offered.

## Getting started

1. Select the exact model and interface, and read its limitations.
2. Back up Home Assistant and the controller settings.
3. For HA integrations, copy the required `custom_components/<domain>` directory to `/config/custom_components/<domain>` using the module guide.
4. Check configuration and restart Home Assistant. Start with read-only checks and compare values against the controller.
5. Never run multiple polling clients on the same serial port.

OpenLVI and Mango Tuya Local default to read-only for setpoints. Only reviewed and explicitly enabled write operations are available. The separate legacy EH-800B release has writable properties without automatic safety rollback. Read its specific warnings. See [write permission guide](docs/WRITE_PERMISSION.md).

## Equipment and verification limits

Hardware evidence applies only to the exact tested device, interface, firmware and operation. Unknown values must remain unknown, not zero. CI, simulator and mocked HA tests are software evidence, not physical acceptance. An unverified feature remains in Research until supported by reproducible evidence.

## Architecture

[Architecture and branch policy](docs/ARCHITECTURE.md) | [Engineering reference](docs/ENGINEERING_REFERENCE.md) | [Manufacturer catalog](docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) | [Register source map](docs/REGISTER_AND_CONTROL_SOURCE_MAP.md)

## Security

Keep native frost, pressure, pump, fire, ventilation and over-temperature protections active. Do not expose raw controller ports to the Internet or use unreviewed writes on operating equipment. Do not commit credentials, local keys or customer-specific identifiers. See [Security](SECURITY.md).

## Contribute

Hardware testers and developers are welcome. Submit an issue with the exact model, firmware, transport, tested commit, expected and observed behavior, and redacted evidence. Submit focused pull requests with tests. Report failures and skipped tests as well as successful results.

[Issues](https://github.com/artepe/Open-HVACBridge-homeassistant/issues) | [Contributing guide](CONTRIBUTING.md) | [Changelog](CHANGELOG.md) | [Core test workflow](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/openlvi-core.yml) | [MIT license](LICENSE)

Independent project. Not affiliated with or endorsed by device manufacturers.
