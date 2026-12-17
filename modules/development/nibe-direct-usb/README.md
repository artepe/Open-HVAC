# NIBE Direct USB

**Status:** development / hardware evidence on one F1355-28, display firmware 9445R7. Planned release: `nibe-direct-usb-v0.1.0-alpha.1` (not released).

## Source and evidence

- [USB driver v2 development](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/feature/nibe-emmy-usb-v2/tools/nibe_usb_v2)
- [Latest archive research and tools](https://github.com/artepe/Open-HVACBridge-homeassistant/tree/research/nibe-f1355-emmy-archive-20261208)
- [USB discovery PR #43](https://github.com/artepe/Open-HVACBridge-homeassistant/pull/43)
- [Passive RS485 research PR #42](https://github.com/artepe/Open-HVACBridge-homeassistant/pull/42)
- [Panel curve correlation](https://github.com/artepe/Open-HVACBridge-homeassistant/commit/9210f83ce383a8758f3389d5988a8523a6f0c1af)

Verified scope: CDC ACM identity, selected RI reads, register 47007 corresponding to S1 curve (6 and 7), WI acknowledgement and RI restoration in the supplied Terminal trace. No general register write or flash export support is claimed. RS485 remains an independent research transport.

## Target module layout

- Dedicated transport and typed register metadata.
- Home Assistant config entry, coordinated read-only polling, sensor and alarm entities, native diagnostics and dashboard support. Optional CLI and offline export analyzer for development.
- Native settings entities only after separate write acceptance; disabled by default, exact model/firmware and reviewed parameter allowlist. Local maintenance CLI remains optional.
- Tests and fixtures, installation guide, compatibility matrix, changelog and independent ZIP.

## Alpha gates

Review the archive and preserve all required upstream license and copyright notices, exclude customer exports and vendor firmware, test reply parsing and failed/partial I/O, verify exclusive access and RTS/CRLF shutdown, establish safe uncertain-write handling and confirm physical-panel restoration. No raw memory access or generic remote write endpoint. Document the console's USB-reset hang risk and test the supported host platforms on authorized equipment. Home Assistant OS USB access, stable entity IDs, config-entry setup/unload, availability, recorder compatibility and long-duration operation are primary alpha acceptance targets. Do not expose a raw write service. Preserve existing integration domains.

Do not package the entire research directory. No download branch or release is created by this index.
