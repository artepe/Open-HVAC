# Research

Research is not a supported device list. This index separates unverified device compatibility, experimental software, and unfinished work from the exact physical observations in the [hardware evidence section](../README.md#hardware-verified-development). A working protocol response does not establish decoded semantics, write safety, or a released integration.

## Device and protocol research

| Subject | Current evidence and unresolved work | Source |
|---|---|---|
| Ouman EH-201/L, EH-202, EH-203 native RS232, other EH-200 variants | External reference profiles only; wire identity and individual hardware compatibility not established by OpenHVAC | [8 reference profiles / 72 candidate points](https://github.com/artepe/Open-HVAC/tree/research/upstream-hvac-reference-catalog/research/upstream-hvac) |
| Ouman EH-201/V additional features | Known physical read routes are listed separately. ID 16 fields, writes, full alarms, connected sensor comparisons and HAOS remain unverified | [Field report and limitations](https://github.com/artepe/Open-HVAC/blob/feature/ouman-eh201v-native/research/ouman-eh201v/ouman_eh201v_research.md) |
| Ouman EH-203 Modbus | Manufacturer-documented MODBUS-200 interface and experimental read-only driver; no OpenHVAC physical test | [Development branch](https://github.com/artepe/Open-HVAC/blob/feature/ouman-eh203-modbus-20261108/docs/OUMAN_EH203.md) |
| Ouman EH-800, A203, S203, C203, H23 | Experimental HTTP and model-specific Modbus profiles; not validated across these models | [OpenLVI guide](../docs/OPENLVI_BRIDGE.md) |
| Ouman S105, FLEX I/O, Ouflex family, WL-Base, M-LINK | Manufacturer documents and example profiles; individual model/application validation required | [Protocol catalog](https://github.com/artepe/Open-HVAC/blob/ouman-protocol-catalog-2026-12/docs/OUMAN_PROTOCOL_CATALOG.md) |
| Ouflex additional functions | Earlier physical read report covers one controller/application only. Separate operator-reported numeric write/readback observations do not validate general writes, LCD renaming, firmware access or the entire HA module | [Issue 34 findings](https://github.com/artepe/Open-HVAC/blob/feature/issue-34-ouflex-tool/docs/ouman/ouflex/research/ISSUE34.md) |
| NIBE direct USB / RS485 | USB operations with field evidence listed separately. General writes, RS485 and complete HAOS integration remain unverified | [Development hub](../modules/development/nibe-direct-usb/README.md) |
| Thermia Genesis | Selected physical reads; full firmware-specific semantics, alarm mappings and writes remain unverified | [Development hub](../modules/development/thermia-genesis/README.md) |
| Mango R290 | Captured Tuya profile; most of 770 routes and writes not hardware validated | [Device-specific beta limits](../docs/MANGO_TUYA_LOCAL.md) |
| Swegon CASA ILTO 300–400 Genius | Manufacturer SCB 4.3 map, 70 selected register references; no field communication test | [Research](../modules/development/swegon-casa-genius/README.md) |
| Grundfos MAGNA / MAGNA3 | External GENIbus/Modbus maps; no OpenHVAC hardware validation | [Research](../modules/development/grundfos-magna/README.md) |
| Danfoss ECL, Regin Corrigo | Documented Modbus subsets and automated tests only | [Engineering reference](../docs/ENGINEERING_REFERENCE.md) |
| Danfoss MCX | Application-specific map required; no physical validation or generic writes | [MCX / DEVIreg](../docs/DANFOSS_MCX_DEVIREG330.md) |
| Jäspi Tehowatti / Tehowatti AIR | Documented setback contact or separate MODBUS 40 interface; no hardware acceptance | [Research](../docs/JASPI_TEHOWATTI.md) |
| Roth Touchline PL | Documented isolated relay monitoring example; no Modbus or physical validation | [Research](../docs/ROTH_TOUCHLINE_PL.md) |
| DEVIreg 330 | Documented external setback input; no hardware acceptance | [Research](../docs/DANFOSS_MCX_DEVIREG330.md) |
| BACnet/IP, M-Bus | Experimental read-only discovery / telemetry | [OpenLVI guide](../docs/OPENLVI_BRIDGE.md) |
| Vallox, Siemens, Honeywell, Uponor, Tosibox and other candidates | Site-specific or external research only | [Manufacturer catalog](../docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) |

## Experimental software and external references

| Project | Status |
|---|---|
| [OpenLVI Bridge core](../docs/OPENLVI_BRIDGE.md) | Downloadable experimental multi-vendor integration; not a compatibility guarantee |
| [CO2 blueprints](../docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) | Experimental examples |
| [SCADA](../docs/OPENLVI_EXTENSIONS.md) | Experimental dashboard |
| [ESP32-S3 Ouman](../esp32_s3/README.md) | Prototype |
| [Service Pro](https://github.com/artepe/Open-HVAC/tree/feature/ouman-eh201v-native/tools/service_pro) | Development companion application; EH-201/V session reported physically tested, broader scope unverified |
| [Diagnostic foundation](https://github.com/artepe/Open-HVAC/pull/57) | Offline implementation and automated checks; no new field validation or released Service Pro UI |
| [External HVAC reference catalog](https://github.com/artepe/Open-HVAC/blob/research/upstream-hvac-reference-catalog/docs/UPSTREAM_HVAC_REFERENCE_CATALOG.md) | Research and proposed work, not imported runtime features |

Experimental downloads remain available via [distribution catalog](../modules/catalog.json) and [download instructions](../docs/DOWNLOADS.md). No source files, packages or historical evidence have been removed by this index.

## Experimental example archive

These secondary examples are retained for existing installations, reference and future contributions. They are not active driver development priorities. No hardware verification is implied.

| Example | Download / instructions |
|---|---|
| CO2 ventilation blueprints | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/co2-blueprints), [guide](../docs/FINLAND_BUILDING_AUTOMATION_CATALOG.md) |
| OpenLVI SCADA | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/scada-dashboard), [guide](../docs/OPENLVI_EXTENSIONS.md) |
| Jäspi Tehowatti dry contact | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/jaspi-tehowatti-contact), [guide](../docs/JASPI_TEHOWATTI.md) |
| Roth Touchline PL monitor | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/roth-touchline-pl-contact-monitor), [guide](../docs/ROTH_TOUCHLINE_PL.md) |
| DEVIreg 330 setback | [ZIP branch](https://github.com/artepe/Open-HVAC/tree/download/devireg330-price-setback), [guide](../docs/DANFOSS_MCX_DEVIREG330.md) |

The OpenLVI core, Ouman ESP32 prototype and all Ouman protocol work remain visible in the main project overview. The existing distribution catalog, source, tests and published packages are unchanged.

## Promotion requirements

Record exact model, firmware, transport, date, method, result, raw or redacted evidence, known limitations and the tested commit. Distinguish operator-reported physical evidence, simulated tests, actual HA runtime tests with mocked hardware, and real hardware end-to-end tests. A passing CI job does not promote a device to hardware verified. A physical read does not promote unrelated parameters or writes. Publish reviewed installation instructions and repeatable tests before promoting a driver to a supported release. Preserve license and upstream attribution. Do not publish site identifiers or secrets.
