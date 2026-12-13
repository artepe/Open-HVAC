<div align="center">

# Open HVAC

### Local HVAC monitoring and control for Home Assistant (experimental)



[Device support](#device-support-at-a-glance) · [Download modules](#download-modules) · [Development modules](#development-modules) · [Getting started](#getting-started) · [Equipment and verification limits](#equipment-and-verification-limits) · [Developer guide](CONTRIBUTING.md)

[![Module packages](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/module-packages.yml/badge.svg)](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/module-packages.yml)
[![Core checks](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/openlvi-core.yml/badge.svg)](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/openlvi-core.yml)
[![MIT License](https://img.shields.io/badge/license-MIT-2563eb.svg)](LICENSE)
[![Home Assistant](https://img.shields.io/badge/platform-Home%20Assistant-18bcf2.svg)](https://www.home-assistant.io/)

</div>

---

OpenHVAC is a Home Assistant-first open-source project for heat pumps,
heating controllers, ventilation and building automation using **local
interfaces where technically supported**. Home Assistant is the primary
user interface, automation engine and deployment target. The existing
OpenLVI Bridge integration (`openlvi`) is the multi-vendor core; existing
independently installable integrations remain supported.

The goal is to reduce unnecessary vendor-cloud dependencies, preserve
local ownership of equipment, and make device protocols openly testable.

> [!IMPORTANT]
> **Experimental project.** Hardware evidence exists for Ouman EH-800B,
> NIBE F1355-28, Thermia Genesis and a captured Mango R290 profile.
> Evidence is specific to the tested interface, model, firmware and operation.
> A successful field test is not the same as a released Home Assistant driver.
> Never assume a listed brand implies plug-and-play operation.

## Device support at a glance

| Manufacturer / model | Interface | Hardware evidence | Home Assistant availability |
|---|---|---|---|
| **Ouman EH-800B** | USB | Legacy v0.1.2 physically tested on one controller | [Downloadable legacy module](#download-modules) |
| **NIBE F1355-28** | Direct EMMY COM / USB CDC ACM | Selected register reads; S1 heating curve register 47007 write, readback and restoration on display firmware 9445R7 | [Driver development](modules/development/nibe-direct-usb/README.md); alpha not released |
| **Thermia Genesis** | Modbus TCP | Selected field reads; separate collector reported reading 445/445 addresses in one Genesis 12 inventory; register semantics and full module acceptance pending | [Driver development](modules/development/thermia-genesis/README.md) · [Service Studio and offline demo](docs/thermia-studio.md) · [Mega 14.00 meter](docs/thermia-mega-energy.md) |
| **Mango Energy R290** | Local Tuya 3.5 | Partial evidence for a captured device profile | [Downloadable device-specific beta](#download-modules) |
| **Ouman EH-800, A203, S203, C203, H23** | HTTP / limited model-specific Modbus | Experimental profiles | Experimental OpenLVI core |

NIBE and Thermia have native read-only alpha drivers in the OpenLVI core, with hardware-informed profiles. They are not production-ready or independently released Home Assistant integrations. NIBE direct USB is a distinct transport from RS485 Modbus; Thermia compatibility is firmware-specific. No general write support is claimed for either driver. Ouman is not the project's only hardware-investigated manufacturer.

## Developers and hardware testers needed

OpenHVAC is actively looking for developers, HVAC technicians, building
automation specialists and Home Assistant users to help move experimental
integrations toward reliable, reproducible hardware support.

You do not need to know how to code to contribute. Access to real equipment
and the ability to verify readings against the controller are valuable.

[Join the project or volunteer to test](#contribute) · [Open an issue](https://github.com/artepe/Open-HVACBridge-homeassistant/issues/new)

## What works today

Start with the individual downloadable modules below. The project is experimental,
not a universal plug-and-play integration. Only the legacy Ouman USB module has
a documented hardware-tested release; this does not certify the newer core.

| Evidence level | Scope |
|---|---|
| Hardware-tested legacy release | Ouman EH-800B USB, v0.1.2, one controller |
| Selected field observations | Mango R290 captured profile; NIBE F1355-28 USB; Thermia Genesis Modbus |
| Offline tests | Selected OpenLVI register maps, protocol decoding and package checks |
| Research / unverified | Other model names and site-specific maps; no compatibility promise |

NIBE and Thermia have experimental native read-only drivers in this source tree, with documented field evidence. Dedicated driver releases and physical acceptance of the HA adapters are pending. The
[development index](modules/development/README.md) links the implementation branches,
verification details and release gates.
A single-domain HACS candidate ZIP is built in CI; it is not a published HACS integration.

The core includes a [native heat pump alpha](docs/OPENHVAC_HEATPUMP_ALPHA.md) and a [read-only entity bridge for existing integrations and a Samsung RTU alpha](docs/OPENHVAC_UPSTREAM_EXPANSION.md). Third-party integrations and gateways remain separate installations. These additions are not hardware acceptance or plug-and-play guarantees.

## Development modules

| Module | Interface | Hardware evidence | Development |
|---|---|---|---|
| **NIBE Direct USB** | EMMY COM / USB CDC ACM | F1355-28, 9445R7: selected reads; S1 curve write and readback restoration | [Development hub](modules/development/nibe-direct-usb/README.md) |
| **Thermia Genesis** | Modbus TCP | Selected field reads; complete module acceptance pending | [Development hub](modules/development/thermia-genesis/README.md) |

Planned independent driver alpha releases are not yet published; the primary acceptance target is Home Assistant. The native read-only alpha adapters are included in the experimental OpenLVI core. The separate Thermia diagnostic module is in the distribution catalog. [Development index and release gates](modules/development/README.md).

## Download modules

**Choose only what you need.** Each link opens a small, dedicated download
branch. Select **Code → Download ZIP** on that branch. These snapshots are
automatically maintained from main. Back up your HA configuration before installing.

| Module | What you get | Validation | Download |
|---|---|---|---|
| **Thermia Genesis Diagnostics** | Read-only Modbus TCP, terminal, JSON and MQTT Discovery | Operator TCP read verified; register profile experimental | [Module guide](modules/thermia-genesis/README.md) |
| **OpenLVI Bridge Core** | Ouman, Modbus, BACnet/IP, M-Bus, monitoring and selected controls | Experimental | [OpenLVI ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/openlvi-bridge) |
| **Mango Tuya Local VILP** | Local Tuya 3.5; captured Mango heat pump profile and control panel | Beta / device-specific | [Tuya VILP ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/mango-tuya-local) |
| **Ouman EH-800B Legacy** | Separate USB integration v0.1.2 | Hardware-tested on one device | [Ouman ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/ouman-eh800b-legacy) |
| **CO₂ Blueprints** | Shelly 0–10 V auxiliary ventilation and CO₂ alerts | Experimental | [Blueprint ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/co2-blueprints) |
| **OpenLVI SCADA** | Read-only isometric Lovelace visualization | Experimental | [SCADA ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/scada-dashboard) |
| **ESP32-S3 Ouman Demo** | Prototype controller dashboard and examples | Prototype | [ESP32 ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/esp32-s3-ouman-demo) |
| **Jäspi Tehowatti dry contact** | ESPHome example: local temperature setback for conventional electric boiler, not Modbus | Documented interface; hardware unverified | [Tehowatti ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/jaspi-tehowatti-contact) |
| **Roth Touchline PL monitor** | ESPHome sample for passive local heat-source relay status (NO/COM), no per-zone controls | Documented contacts; hardware unverified | [Roth PL ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/roth-touchline-pl-contact-monitor) |
| **DEVIreg 330 price setback** | Independent circuit price automation via an already commissioned external timer/setback relay | Manufacturer-documented; hardware unverified | [DEVIreg ZIP branch](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/download/devireg330-price-setback) |

**Other download options:** [GitHub Actions module ZIPs](https://github.com/artepe/Open-HVACBridge-homeassistant/actions/workflows/module-packages.yml)
(build artifacts), [versioned releases](https://github.com/artepe/Open-HVACBridge-homeassistant/releases) (when published)
and [SHA256 package checksums](docs/DOWNLOADS.md). See the
[complete downloads and installation guide](docs/DOWNLOADS.md).

> [!NOTE]
> Separate download branches are **not separate HACS repositories**.
> Install these modules manually as documented. The Tuya integration also
> has its own [upstream repository](https://github.com/artepe/chinaheatpump-tuya-local-home-assistant).
> The umbrella repository is not advertised as a single-click HACS integration.

## Getting started

1. [Pick a module](#download-modules) based on your actual device and interface.
2. Download its branch ZIP (or the named ZIP package from Actions/releases).
3. For Home Assistant integrations, copy the included
   **custom_components/<domain>** folder to **/config/custom_components/<domain>**.
   The OpenLVI package also includes its required Ouman USB protocol reader.
4. Back up Home Assistant, restart it, then configure the selected integration
   according to its device-specific guide. Start with **read-only checks**.
5. Confirm values on the physical equipment before using any control entity.

**Write permission:** Both OpenLVI and Mango Tuya Local default to read-only for device setpoints. Open **Settings → Devices & services → (integration) → Configure**, explicitly enable **Allow reviewed writes** or **Enable parameter writes**, and save. Only the specific driver's existing bounded write operations become available. No permission toggle creates undocumented Modbus registers, grants MCX coil control, or changes physical safety protections. See [write permission guide](docs/WRITE_PERMISSION.md).

Installation guides: [Danfoss MCX / DEVIreg 330](docs/DANFOSS_MCX_DEVIREG330.md) · [Roth Touchline PL](docs/ROTH_TOUCHLINE_PL.md) · [Jäspi Tehowatti](docs/JASPI_TEHOWATTI.md) · [OpenLVI](docs/OPENLVI_BRIDGE.md) ·
[Mango Tuya](docs/MANGO_TUYA_LOCAL.md) ·
[Ouman EH-800B](docs/STABLE_RELEASE_v0.1.2.md) ·
[SCADA](docs/OPENLVI_EXTENSIONS.md) ·
[ESP32](esp32_s3/README.md).

## Equipment and verification limits

A manufacturer in the setup menu is not evidence of compatibility. These are specific documented or experimental interfaces; only the indicated physical tests have been reported.

| Equipment | Interface / scope | Current validation |
|---|---|---|
| Thermia Mega S / Genesis | Standalone read-only Modbus TCP and MQTT Discovery | Operator TCP read verified; register mapping requires validation |
| Ouman EH-800B | USB monitoring; legacy and experimental control paths | Legacy tested on one unit |
| **NIBE F1355-28 (9445R7)** | Direct EMMY COM / USB CDC ACM; selected reads and specific S1 curve write/readback/restoration | Hardware evidence on one unit; [development driver, unreleased](modules/development/nibe-direct-usb/README.md) |
| **Thermia Genesis** | Modbus TCP; firmware-specific telemetry and diagnostics | Selected field reads; [development driver, unreleased](modules/development/thermia-genesis/README.md); physical writes unverified |
| Mango Energy R290 heat pump | Captured Tuya 3.5 profile with 770 parameter routes | Partial device evidence; other routes experimental |
| Ouman EH-800, A203, S203, C203, H23 | HTTP / limited model-specific Modbus profiles | Experimental |
| Swegon CASA Genius, Danfoss ECL, Regin Corrigo | Documented Modbus subsets | Automated tests only |
| BACnet/IP and wired M-Bus devices | Selected read-only discovery / telemetry | Experimental |
| Jäspi Tehowatti electric boiler | Isolated NO dry-contact temperature setback (Shelly / ESPHome) | Manufacturer documented, not hardware tested |
| Jäspi Tehowatti AIR with MODBUS 40 | Modbus RTU; requires user-provided verified read-only register list | Vendor model in OpenLVI; no automatic point map |
| Roth Touchline PL, 8-channel 230V | Standalone ESPHome read-only monitoring of unused isolated heat-source relay; **no Modbus** | Manufacturer-documented output; hardware unverified |
| Danfoss MCX programmable controllers | Optional RS485 Modbus RTU with application-exported, operator-supplied read-only point list | Hardware/program unknown; no automatic register map or writes |
| DEVIreg 330 (+5...+45 C) | External 5 C setback, via separate correctly installed relay and per-zone HA price blueprint; **not Modbus** | Manufacturer-documented feature; hardware unverified |
| Vallox, Siemens, Honeywell, Uponor, Tosibox and others | Candidate integrations and/or site-specific maps | Research; not universal plug-and-play |

For the NIBE and Thermia research tracks, see [Development modules](#development-modules). The native alpha adapters are experimental and not independently released.

For exact point maps, limitations and references, read the
[engineering reference](docs/ENGINEERING_REFERENCE.md),
[manufacturer catalog](docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) and
[register/source map](docs/REGISTER_AND_CONTROL_SOURCE_MAP.md).

## Architecture

- **main** — reviewed source of truth for all modules and documentation.
- **feature/*** — development and testing branches; open pull requests to main.
- **download/*** — automatically generated, isolated module snapshot branches.
- **modules/catalog.json** — explicit allowlist controlling what each ZIP contains.
- **tools/package_modules.py** — reproducible standalone ZIPs and SHA256 manifest.
- **GitHub Actions** — validates every package, publishes download branches
  from main and attaches standalone ZIPs to version-tagged releases.

[Architecture and contribution rules](docs/ARCHITECTURE.md) ·
[Module catalogue](modules/catalog.json) ·
[Downloads](docs/DOWNLOADS.md)

## Security and project scope

Local-first does not mean every product is automatically offline: some devices
need a provisioned local key or a separately validated physical interface.
Do **not** expose raw controller ports directly to the internet.
Keep manufacturer frost, pressure, fire, pump and overheat protection active;
do not let Home Assistant replace safety-rated control.

The project **does not bundle cloud-dependent EZVIZ camera proxies**.
See [Security](SECURITY.md) for vulnerability reporting and safe deployment.

## Contribute

We need contributors in the following areas:

- **Hardware testing:** verify readings on real heat pumps, ventilation units
  and building automation controllers, especially NIBE, Thermia, Ouman,
  Swegon and other documented research targets.
- **Development:** improve Python and Home Assistant integrations, Modbus,
  BACnet and USB protocol support, automated tests and error handling.
- **Documentation and field feedback:** improve installation instructions,
  document firmware differences and report reproducible compatibility issues.

To volunteer, open an issue titled `Hardware tester: manufacturer and model`
or `Developer: area of interest`. For hardware reports, include the exact
model, firmware version, interface, expected and observed behavior, and
redacted logs where available. Do not share credentials or local keys.

Start with read-only testing. Verify readings against the physical controller
and do not enable unreviewed writes on live equipment. Unsupported functions
should remain read-only. Developers can submit focused pull requests with
tests and documented evidence.

Both small contributions and longer-term collaboration are welcome.

[Report an issue](https://github.com/artepe/Open-HVACBridge-homeassistant/issues) · [Contributing guide](CONTRIBUTING.md) ·
[Changelog](CHANGELOG.md) · [MIT license](LICENSE)

<sub>Independent community project. Not affiliated with or endorsed by device manufacturers.</sub>
