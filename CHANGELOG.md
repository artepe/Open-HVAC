# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Service Pro Studio 0.15.0](tools/service_pro/README.md) for macOS

- Added a standalone Apple silicon build with the native Studio, 98 public point templates and a Finnish EH-203 2.16 practice panel. No previous Service Pro app is required.
- Shared the LCD menus, verified setting editor and schedule controls with the web panel. Changes in practice mode stay in memory. RS-232 sessions start read-only.
- Kept private dashboard upgrades separate. Added tests for cancelled edits, undo, CSV, cross-window changes and session resets. Tested with synthetic readings only.

## Open HVAC 1.3.0 for Home Assistant and Advanced (source builds)

- Added a separate, read-only Lämpöässä 203GT RS-232 profile and a native reader option in eh203-native 0.2.0. Based on [one controller report](https://github.com/artepe/Open-HVAC/issues/115) with simulated regression tests. The heater indication is unverified and disabled by default in Home Assistant.

- Added [USB discovery](docs/HOME_ASSISTANT.md#usb-discovery) for EH-800, EH-800B, C203 1.5.4 and S203 16M 3.0.10. Confirming a discovered unit starts monitoring with controls disabled.
- Reuse the same entry when a discovered EH-800 moves to another port. Verify the unit, model and version before polling or changing settings. Keep C203 and S203 entries tied to the local connection.
- Added Finnish setup and options forms. Tested the EH-800B 3.1.3 identity and 28 measurements on hardware. Tested the Home Assistant flows, port changes and COM5 models with simulated devices.

## Open-HVAC Advanced 1.2.0 (experimental)

- Added [Ouflex Studio](docs/ADVANCED.md#ouflex-studio) for local editing, simulation, alarms and CSV export, with a three-circuit example. The package excludes the live program loader and private project files.
- Added optional H1 and H2 room targets on C203 1.5.4 USB/RTU and S203 16M 3.0.10 USB for the Advanced integration. New Advanced connections start with writes disabled.
- Packaged the controller-specific service tools, including mapped C203, S203 and F1345 settings and site-reviewed Ouflex points. See [installation and limits](docs/ADVANCED.md) or [asennusohje suomeksi](docs/ADVANCED_FI.md).

## Open HVAC 1.2.0 for Home Assistant Marketplace

- [Install Open HVAC](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration) with its drivers and Service Desk on Home Assistant 2026.11 or later. The [distribution repository](https://github.com/artepe/open-hvac-marketplace) contains just the Open HVAC integration.
- Added climate and building automation categories and Modbus, local network and serial connectivity filters. The manual ZIP continues to include the serial dependency for earlier Home Assistant versions.
- The Home Assistant integration check now accepts the source ZIP of a Marketplace release. [Release procedure](docs/releases/hacs.md)

## Unreleased

### EH-203 panel 0.3.0 (experimental)

- Added the [Finnish emergency display](tools/eh203_panel/README.md) with a 16 × 4 keypad view, filterable settings, supply calculation details, heating curves and a change journal. The original English panel is available at `/en`.
- Enabled guarded changes to 88 mapped settings on 2.16, three circuit modes, two relay overrides, simple night setbacks and local time sync. Live writes are on by default. Use `--read-only` for monitoring only.
- Added an optional [one-hour phone view](tools/eh203_panel/README.md#phone-access) for trusted networks. It shares the same permissions without encryption or a password. No Wi-Fi listener opens by default.
- Documented [room and clock observations](docs/ouman/eh203/2.16/observations-20261230.md) and [outdoor delay rounding](docs/ouman/eh203/2.16/delay-20261230.md) on one EH-203 2.16.

### EH-800B V3.1.3

- Added [Advanced tools](tools/eh800/README.md) for L1 curve and schedule projects, a read-only PI trace, local B2 graphics editing and byte comparisons across 33 USB exports. Only the L1 point command can write a single confirmed supply point.
- Corrected Service Pro tuning units, guarded label edits when the stored file contains transfer padding and warned about delayed valve movement after writing manual position 92. [USB tests and firmware status](docs/ouman/eh800b/README.md)

### Service visits and package checks

- Review attention and changed readings across controllers and open the affected device directly. Try the [three-brand example](docs/SERVICE_DESK.md#replay-a-three-brand-visit) offline.
- Show Daikin alarm transitions, including alarms absent at both ends of a recording. Retain the latest 180 events and report counts for the full recording. Include recorded pump and compressor data.
- Reject ambiguous Thermia fields and failed reads carrying values. Single-scan Daikin files no longer compare a reading to itself.
- Check package contents and copied Home Assistant integrations locally with [the included checker](docs/GETTING_STARTED.md#check-a-package-or-installed-integration).
- The [project website](website/README.md) opens in English and includes both browser demos. Finnish remains available.

### Service Desk and Home Assistant 1.1.1 preview

- Recheck the single-use preview after waiting for a poll. If the caller disconnects during a write, finish tracking that attempt before allowing another operation.
- Separate immediate readback from the next fresh reading of the same setting. Highlight later differences and require a new selection when a controller reloads.
- Preview a service report, save it as text or print to PDF. The summary includes indicator changes, missing and recovered readings, Fidelix list totals and follow-up checks. It omits site labels and individual measurements.

### Service Desk and Home Assistant 1.1.0 preview

- Added an administrator sidebar for 17 profiles, session trends, attention indicators, baseline comparisons and summary reports.
- Added single-use, time-limited setting previews for nine existing control profiles. The Airfi preview and driver use the same operating-state checks. Stale polls and replaced sessions block changes.
- Added a portable demo and a read-only viewer for saved Thermia, Daikin and Fidelix records. Both [packages](docs/SERVICE_DESK.md) include the offline demo.
- Documented [control coverage](docs/CONTROL_COMPARISON.md), including the separate service tools for NIBE and EH-203.

### Other changes

- Service Pro Studio 0.13.0 preserves damaged drafts, warns on failed autosave and retains the selected point profile. EH-203 and Ouflex open with edits disabled.
- NIBE Service Pro 0.3.1 adds startup recovery, keyboard search and zoom. It clears stale readings when the dashboard loses contact with the service.

- Open HVAC and standalone Ouflex diagnostics report failures as counts. They omit point identifiers, raw errors and controller-provided identity fields.
- ZIP builds verify the new archive before replacing the old one. Package builders reject linked inputs, and HACS checks files and destinations before removing an earlier integration.
- Added offline checks for guide links, JSON data and accidental local identifiers in tracked text.

- Added a [dedicated Ouflex A monitor](docs/ouman/ouflex/ouflex-a.md). It checks the Modbus identity on each poll and reads only the points in a pasted application map.
- Added [Airfi Model 60](tools/airfi/README.md) monitoring, an optional Home Assistant fan selector and a CLI with explicit confirmation and preset backups.
- Added [Fidelix offline helpers](tools/fidelix/README.md#saved-register-words) for decoding saved register words and comparing a point's value and control mode over time.

- Added an [offline Fidelix FX-3000-C reader](tools/fidelix/README.md) for Finnish operator lists. It distinguishes active alarms from pending acknowledgements and reports changes in measurements and control modes.
- Open-HVAC is available under the [MIT License](LICENSE) again. The packages of 1.0.1 contain the earlier Open-HVAC Noncommercial License 1.0. The contributor license agreement has been removed.
- Added an experimental [Ouflex console tool](tools/ouflex_console/README.md): USB and serial port detection, receive-only boot log capture, boot log analysis and allow-listed shell inspection. Not yet tested on a controller. [Console notes](docs/ouman/ouflex/console/README.md) list what is known from vendor update packages, the operating system and services read over the network read-only (the RPC file server serves the whole root filesystem, a login runs on the `ttyS0` console, the network has only FTP, and the boot services are listed), and that Ouman's documented USB connection is the Ouflex BA Tool over a network link, not a serial console.
- Added an experimental [application loader for the legacy Ouflex](docs/ouman/ouflex/loader/README.md). It backs up the controller's application, sends a finished one and waits until it has started. It does not create applications, and it is for test controllers only.
- [Ouflex research update 2026-12-28](docs/ouman/ouflex/research/STATUS-2026-12-28.md): the bench unit runs EK1 with our own settings and one changed wire, sent without Ouflex Tool. It controlled three circuits with simulated sensors, also after a restart. Warns that EK1 drives the DHW valve output to 100 % when the DHW sensor is missing, that losing the DHW anticipation sensor opens the same valve, and that manual control stays on when the connection is lost.
- [Ouflex research update 2026-12-22](docs/ouman/ouflex/research/STATUS-2026-12-22.md): every Modbus row of the factory application write-tested on hardware. Inputs, outputs and time program states accept writes in manual mode, although the map marks them read-only. Time programs, exceptions and special days can be edited over Modbus; the record format is documented. Warns that the point description used by the FTP import can describe an application that is no longer running.
- New Open HVAC TCP setups select supported setpoint controls by default, after panel and device verification. New standalone Ouflex entries select mapped controls by default. Existing configurations retain their write permissions; map replacement still disables Ouflex writes.
- The EH-203 panel enables guarded writes by default on startup, with `--read-only` as an explicit opt-out. Service Pro honors that opt-out. Read-only transports and laboratory safeguards are unchanged.
- Adding an Ouflex controller that is already configured says so instead of reporting a failed connection.
- The C203 view highlights values at the lower limit again.
- The NIBE F1355 guide, the Ouflex project reader's errors and the remaining Finnish labels and messages in the service window are now in English.
- Added a [Thermia Mega recorder](tools/thermia/README.md): readings and alarms over Modbus TCP, a page about each alarm and a simulated pump. It can also change 11 settings on Genesis 12, which is experimental. Two real pumps have been read, a Mega M with Genesis 12.1 and a Mega S with Genesis 9.01, and the heating curve has been changed on both.
- Documented EH-203 write tests on one isolated controller with firmware 2.16: all 88 mapped fields, 11 settings that are stored in two blocks, and codes for modes, relay overrides, input roles and routing. The [write status](docs/ouman/eh203/README.md#write-status-by-block) also covers the weekly schedules: the heating and DHW blocks held 28 events and the relay blocks 16. No new controls.
- Set the clock of an EH-203 2.16 over RS-232 and followed its [clock, weekday and schedules](docs/ouman/eh203/2.16/clock-schedules-20261227.md). Night reductions and relay events written over the bus are carried out, and they follow a weekday counter that is separate from the date. A DHW boost started, but its "off" event did not end it, so do not write one.
- Gave an EH-203 2.16 its [outdoor and room temperatures over RS-232](docs/ouman/eh203/2.16/bus-measurements-20261227.md) and followed what it does with them: the heating curves from −40 to 35 °C, the outdoor delay, the room compensation and the summer stop of the pump. The same setting for a DHW measurement makes the controller restart again and again. The offline decoder has a new `estimate_curve` for any outdoor temperature. No new controls.
- The EH-203 panel now also lists the relay events in the second schedule block, IDs 10 and 11. They were read by the bench tools but missing from the weekly schedule.
- The EH-203 readers accept the second 60, which the controller shows for a moment before its minute changes. The panel showed no clock for that cycle, and the offline analysis stopped.
- Added EH-203 offline event analysis and an experimental Home Assistant status hint without adding serial requests.
- Service Pro Studio is now in English: the macOS app, the service window, its messages and the Studio documentation. Projects saved with the earlier Finnish block and port names still open.
- The EH-203 panel no longer refuses changes to a three-point heating curve because of the two points that curve does not use.

Home Assistant:

- Open HVAC can change the 15 L1 settings of an EH-800 and the numbers, lists and switches of an Ouflex point map. Changes are off until a value from the controller's own panel matches a fresh reading.
- Open HVAC reads the Ouflex point map from the controller or from an Ounet XML description, lets you choose the points and shows alarm details and the connection. One missing point no longer hides the others.
- Open HVAC stops when an Ouflex point map is clearly for another application than the one on the controller. The description stored on a controller can be out of date after a restore.
- Turning changes on or off in Open HVAC no longer leaves unavailable entities behind.
- Open HVAC has diagnostics for problem reports, without addresses, device paths or point names.
- The separate EH-800 and Ouflex integrations get fixes but no new features. See [how to move to Open HVAC](docs/MOVE_TO_OPEN_HVAC.md).
- EH-800: one damaged line in the measurement reply no longer moves the following values to the wrong names. An incomplete reply is asked again and never shown.
- EH-800: an unplugged controller is logged once. The entities no longer name a device, which Home Assistant would reject from 2027.8.
- Ouflex: when the controller stops answering, the poll ends after three points. An unplugged controller held a map of 100 points, and every write, for five minutes.
- Measurements of all three integrations have long-term statistics. Running totals and durations do not.

Changing settings:

- Service Pro sent an EH-800 change up to three times when the reply was late. Every change is now sent once and checked with a separate read.
- C203, S203, NIBE F1345 and Mango: a lost acknowledgement no longer ends a change as an error. The readback decides, and a change that cannot be read back is reported as unconfirmed.
- EH-800, C203, NIBE F1345 and Mango settings, controller names and Ouflex display images are logged before they are sent, so a lost connection leaves an entry. Undo stops if the setting has changed since.
- An emptied field was written as 0 in the C203 and EH-800 views. It is now refused. C203 settings are edited in the table, which also works in the macOS app.
- EH-203: undo restores the exact value the controller held, also outside the limits for new values. The settings page of Service Pro no longer clears a value while it is being typed.

Service Pro Studio:

- The installers of the C203 and NIBE F1345 views work with the current Studio again.
- A broken Ouflex reply no longer stops live monitoring. The app shows error details, questions from its pages and its real version.
- `test_studio.sh` works again and can test the sources without a built app. `build_studio.sh --eh203` accepts a relative path for the new app.

Packages and tests:

- Added a builder for a [repository that HACS can install the Open HVAC integration from](docs/releases/hacs.md), and an icon for the integration in Home Assistant 2026.3 and later.
- The integrations no longer ask for one exact version of `pyserial`, which could conflict with the one in Home Assistant.
- Links in the guides of the release packages work.
- CI sets up all three integrations in Home Assistant and runs the service tests, the Swift tests, lint and a syntax check of the pages.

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
