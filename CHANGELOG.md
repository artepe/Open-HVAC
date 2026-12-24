# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

- Added an experimental [Ouflex console tool](tools/ouflex_console/README.md): USB and serial port detection, receive-only boot log capture, boot log analysis and allow-listed shell inspection. Not yet tested on a controller. [Console notes](docs/ouman/ouflex/console/README.md) list what is known from vendor update packages, the operating system and services read over the network read-only (the RPC file server serves the whole root filesystem, a login runs on the `ttyS0` console, the network has only FTP, and the boot services are listed), and that Ouman's documented USB connection is the Ouflex BA Tool over a network link, not a serial console.
- [Ouflex research update 2026-12-22](docs/ouman/ouflex/research/STATUS-2026-12-22.md): every Modbus row of the factory application write-tested on hardware. Inputs, outputs and time program states accept writes in manual mode, although the map marks them read-only. Time programs, exceptions and special days can be edited over Modbus; the record format is documented. Warns that the point description used by the FTP import can describe an application that is no longer running.
- New Open HVAC TCP setups select supported setpoint controls by default, after panel and device verification. New standalone Ouflex entries select mapped controls by default. Existing configurations retain their write permissions; map replacement still disables Ouflex writes.
- The EH-203 panel enables guarded writes by default on startup, with `--read-only` as an explicit opt-out. Service Pro honors that opt-out. Read-only transports and laboratory safeguards are unchanged.

- Added an experimental [Thermia Mega recorder](tools/thermia/README.md): readings and alarms over Modbus TCP, a page about each alarm, a simulated pump and guarded changes to 11 settings on Genesis 12. It has not been run against a real pump yet.
- Service Pro Studio is now in English: the macOS app, the service window, its messages and the Studio documentation. Projects saved with the earlier Finnish block and port names still open.

## [1.0.1] - 2026-12-20

Package versions: Home Assistant, EH-800B, Ouflex, C203, S203, Modbus 203 and EH-201/V 1.0.1; EH-203 native 0.1.0; EH-203 virtual display 0.2.0; NIBE F1355 0.1.0-alpha.2.

- Added an experimental EH-203 native RS-232 reader, a Home Assistant monitoring profile and an installation sheet. The [2.18 report](docs/ouman/EH203_RS232.md) documents the 71-block capture and the isolated setting restoration trial.

- Added the experimental [EH-203 virtual display](tools/eh203_panel/README.md) with read-only RS-232 polling, an offline demo, heating curves, schedules and CSV export.

- Fixed a poll/write race in the EH-203 virtual display that showed the old value for 20–40 s after a write. The display package now includes `lcd.js`.

- The EH-203 virtual display can change a limited set of setpoints. The demo writes to an in-memory simulator. A real controller needs `--allow-writes`; each write is checked against two fresh reads, sent once, verified by two readbacks, journaled and undoable.

- New releases use the Open-HVAC Noncommercial License 1.0. It prohibits sales, paid access and bundling with paid devices or services.
- Added the Open-HVAC Contributor License Agreement v1.1 and per-revision acceptance for pull requests. Every package includes both LICENSE and CLA.md.
- Added a standalone NIBE F1355 package and a license check for all release archives. Rebuilt EH-201/V as 1.0.1 to distinguish it from the previous package.

- Fixed EH-800 duplicate writes and added independent verification. C203, F1345 and Ouflex require the previous reading for setting changes. S203 test writes now check the map, acknowledgement, readback and restoration separately.
- Both Ouflex integrations use the alarm masks from the point map. Ouflex controls default to off and map replacement disables them.
- F1345 telemetry ignores old and duplicate readings per register and counts network delay toward expiry.
- Open HVAC TCP changes require confirmation in Configure after setup or upgrade. EH-20x controls check MODBUS-200 identity. Added the automatic alarm acknowledgement warning to all three MODBUS-200 sheets.

- Added the Open HVAC Home Assistant setup wizard for Ouman and NIBE, a read-only F1345 Service Pro relay and 16 illustrated English installation sheets.
- Added Linux serial paths and stable serial links to the C203 service console reader.

## [1.0.0] - 2026-12-15

First release with all supported controllers in one place and writes enabled on every transport that has a known write command.

### Added
- C203 1.5.4: setting writes over Modbus RTU (FC16) and over the COM5 Mini-USB console (`SETVALUE`). 360 settings and selections are writable; the Service Pro view has a **Change** button for them.
- ESP32-S3 RS-485 bridge firmware 20261215.4 with a `WRITE` command (FC16, one to four registers).
- S203 16M 3.0.10: Mini-USB console tool and point map (640 points, 618 with a Modbus register); `s203_usb.py set` changes a setting and keeps it.
- C203 1.5.4: Modbus RTU reader, COM5 USB reader, Service Pro add-on and map generator.
- Ouflex: engineering project reader (`tools/outool/project.py`, `nrbf.py`), integrated display notes and the 14 Dec 2026 research status.
- EH-800B: USB protocol reference (`docs/EH800B_USB_PROTOCOL.md`) and setup guide (`docs/EH800B_USB.md`).
- Project files: CONTRIBUTING, SECURITY, issue and pull request templates, pyproject.toml, and a GitHub Actions test workflow (Python 3.10, 3.12, 3.13).

### Changed
- Ouflex: settings and selections in Ounet/FTP imports become number and select entities; CSV rows marked RW with limits become number entities. Refreshing the map from FTP keeps the write option as it was. The separate write policy JSON is no longer used by the Home Assistant integration.
- EH-800B: number entities show the controller's real values (read with `GET PROPERTY` every five minutes) instead of built-in starting values.
- Everything is in English: documentation, tool messages, the C203 Service Pro view, and the C203 and S203 point maps (generated from Ouman's English device templates; S203 keeps the Finnish name as `name_fi`). The Ouflex FTP import prefers the controller's English point description.
- Each controller has its own release archive (`tools/release/build_releases.py`, notes in `docs/releases/`).

### Fixed
- EH-800B: the sensor platform failed to start on current Home Assistant because it called a config-entry-only refresh from a YAML platform.
- EH-800B: a late reply to an earlier command no longer hides the reply the driver is waiting for; negative values read back correctly.
- Ouflex: poll reads are no longer appended to the audit journal, which grew without limit.

### Repository
- Old feature and research branches are kept as `archive/<branch>` tags instead of branches. Restore one with `git push origin refs/tags/archive/<branch>:refs/heads/<branch>`.

## [0.1.2] - 2026-11

EH-800B USB integration, kept on the [`stable/v0.1.2`](https://github.com/artepe/Open-HVAC/tree/stable/v0.1.2) branch.

[1.0.1]: https://github.com/artepe/Open-HVAC/releases?q=v1.0.1
[1.0.0]: https://github.com/artepe/Open-HVAC/releases?q=v1.0.0
[0.1.2]: https://github.com/artepe/Open-HVAC/tree/stable/v0.1.2
