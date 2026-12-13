# OpenHVAC

Local HVAC monitoring, diagnostics and selected control for Home Assistant.

OpenHVAC is an independent open-source project for heat pumps, heating controllers, ventilation and building automation. It uses local interfaces where available. OpenLVI Bridge (`openlvi`) is the experimental multi-vendor integration; the legacy Ouman and Mango integrations remain separately installable.

[Hardware evidence](#hardware-verified-development) | [Downloads](#download-modules) | [Research](research/README.md) | [Contributing](CONTRIBUTING.md)

The operator reports testing almost all features on the Ouman Ouflex and EH-800B bench units. The [Ouflex and EH-800B test report](docs/ouman/bench/README.md) lists the checks backed by recorded results, remaining gaps and offline analysis tools. Coverage applies to the tested configurations only.

## Hardware-tested release

| Model | Interface | Tested scope | Installation |
|---|---|---|---|
| Ouman EH-800B | USB CDC ACM | Legacy v0.1.2 on one controller; indexed measurements and selected property operations. Not all channels decoded. PID and manual valve writes are hazardous and lack automatic rollback. | [Release and limitations](docs/STABLE_RELEASE_v0.1.2.md), [pinned branch](https://github.com/artepe/Open-HVAC/tree/stable/v0.1.2) |

## Hardware-verified development

These are documented physical observations reported by the project operator. They do not establish full driver acceptance, long-term reliability or compatibility with other models.

| Model / tested version | Interface | Physical evidence | Not established / delivery |
|---|---|---|---|
| Ouman EH-201/V, 1.28 (15 Oct 2007) | Native RS232, 4800 8N1 | 256 IDs surveyed, 58 responded with data, 198 rejected. Identity, selected read routes, reported valve position (30%), status and sensor fault marker. HA Core 2026.12.1 macOS test with 17 entities and Service Pro read session reported. | Development branch; no verified writes, full settings map, physical comparison of valid temperature sensors or HAOS deployment. [Report and fixtures](https://github.com/artepe/Open-HVAC/blob/feature/ouman-eh201v-native/research/ouman-eh201v/ouman_eh201v_research.md) |
| NIBE F1355-28, display 9445R7 | Direct EMMY COM / USB CDC ACM | Identity, selected RI reads, S1 curve register 47007 changed 6 to 7, read back and restored to 6. | Unreleased driver; general writes, RS485 and HAOS acceptance unverified. [Evidence](modules/development/nibe-direct-usb/README.md) |
| Thermia Genesis | Modbus TCP | Selected field reads; separate collector reported 445/445 responding addresses in one Genesis 12 inventory. | Standalone diagnostic tool available; semantics and firmware-specific compatibility incomplete, no general physical write acceptance. [Evidence](modules/development/thermia-genesis/README.md) |
| Mango Energy R290, captured Tuya profile | Local Tuya 3.5 | Selected device-profile operations and writes reported on physical equipment. | Device-specific beta; most of 770 routes not physically verified. [Scope and limitations](docs/MANGO_TUYA_LOCAL.md) |
| Ouman Ouflex, device 2.3.3, application 1.1.2 | Modbus TCP | Earlier hardware summary reports 240/240 point reads and 24/24 calendar block reads. No writes or LCD comparison in that run. Separate operator-reported numeric write/readback observations are recorded in issue 34. | Experimental branches; application-specific map required, no general write, renaming or HA acceptance claim. [Physical summary](https://github.com/artepe/Open-HVAC/blob/feature/issue-34-ouflex-tool/docs/ouman/ouflex/research/hardware-summary.json), [issue 34 limitations](https://github.com/artepe/Open-HVAC/blob/feature/issue-34-ouflex-tool/docs/ouman/ouflex/research/ISSUE34.md) |

## Ouman development and research

Ouman remains a primary development focus. In addition to the EH-800B release, EH-201/V and Ouflex hardware observations above, the project retains all Ouman research and experimental profiles: EH-201/L, EH-202, EH-203 (native RS232 and Modbus), EH-800 HTTP, A203, S203, C203, H23, S105, FLEX I/O, Ouflex family (including model-specific verification for XL), WL-Base and M-LINK. These are not a supported device list.

[Ouman research and model-specific sources](research/README.md#device-and-protocol-research) | [Ouman universal profiles](docs/OUMAN_UNIVERSAL.md) | [Development drivers and Service Pro](modules/development/README.md)

## Download modules

Choose the module that matches your equipment. Download branches are generated from main; select Code, Download ZIP. Back up your HA configuration before installing.

| Module | Status | Download / instructions |
|---|---|---|
| Ouman EH-800B legacy | Hardware-tested v0.1.2, one controller | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/ouman-eh800b-legacy) |
| Mango Tuya Local VILP | Device-specific beta; partial physical evidence | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/mango-tuya-local) |
| Thermia Genesis Diagnostics | Standalone read-only; TCP read evidence, register profile experimental | [Module guide](modules/thermia-genesis/README.md) |

### Experimental core and Ouman prototype

These packages are available for development and controlled testing. They are not hardware-verified releases.

| Module | Download / instructions |
|---|---|
| OpenLVI Bridge Core | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/openlvi-bridge), [guide](docs/OPENLVI_BRIDGE.md) |
| ESP32-S3 Ouman demo | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/esp32-s3-ouman-demo), [guide](esp32_s3/README.md) |

Other experimental examples (ventilation, SCADA, Roth and DEVIreg) remain available in the [research and example archive](research/README.md#experimental-example-archive). They are not active driver priorities.

[Distribution catalog](modules/catalog.json) | [Download guide and checksums](docs/DOWNLOADS.md) | [Releases](https://github.com/artepe/Open-HVAC/releases) | [Package workflow](https://github.com/artepe/Open-HVAC/actions/workflows/module-packages.yml)

The download branches are not individual HACS repositories. A single HACS-installable core is not currently offered.

## Getting started

1. Select the exact model and interface, and read its limitations.
2. Back up Home Assistant and the controller settings.
3. For HA integrations, copy the required `custom_components/<domain>` directory to `/config/custom_components/<domain>` using the module guide.
4. Check configuration and restart Home Assistant. Start with read-only checks and compare values against the controller.
5. Never run multiple polling clients on the same serial port.

OpenLVI and Mango Tuya Local default to read-only for setpoints. Only reviewed and explicitly enabled write operations are available. The separate legacy EH-800B release has writable properties without automatic safety rollback. Read its specific warnings. See [write permission guide](docs/WRITE_PERMISSION.md).

## Verification limits

Hardware evidence applies only to the exact device, interface, firmware and operation tested. Unknown values remain unknown; CI and simulations are not physical acceptance. See the [research criteria](research/README.md#promotion-requirements).

## Architecture

[Architecture and branch policy](docs/ARCHITECTURE.md) | [Engineering reference](docs/ENGINEERING_REFERENCE.md) | [Manufacturer catalog](docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) | [Register source map](docs/REGISTER_AND_CONTROL_SOURCE_MAP.md)

## Security

Keep native frost, pressure, pump, fire, ventilation and over-temperature protections active. Do not expose raw controller ports to the Internet or use unreviewed writes on operating equipment. Do not commit credentials, local keys or customer-specific identifiers. See [Security](SECURITY.md).

## Contribute

Hardware testers and developers are welcome. Submit an issue with the exact model, firmware, transport, tested commit, expected and observed behavior, and redacted evidence. Submit focused pull requests with tests. Report failures and skipped tests as well as successful results.

[Issues](https://github.com/artepe/Open-HVAC/issues) | [Contributing guide](CONTRIBUTING.md) | [Changelog](CHANGELOG.md) | [Core test workflow](https://github.com/artepe/Open-HVAC/actions/workflows/openlvi-core.yml) | [MIT license](LICENSE)

Independent project. Not affiliated with or endorsed by device manufacturers.
