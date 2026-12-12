# Ouman EH-800B USB service port research

## Scope

This note records observations from one owner-authorized Ouman EH-800B test unit
running firmware V3.1.3. It documents the USB CDC-ACM service interface and
supplements the Home Assistant integration notes in
[EH800B controls](EH800B_CONTROLS.md). It is not a claim of compatibility with
other EH-800 models, firmware versions or parameter maps.

Device serial numbers, site measurements, parameter values, configuration
dumps, trend/alarm logs and vendor binary files are intentionally not included.

## Observed interface

The tested USB service port presented a text command prompt and did not behave
as Modbus. The controller's documented command listing did not include the
property operations below; they were discovered during controlled protocol
research:

- `GET PROPERTY <id>` returned a named property with its ID, reported bounds
  and current raw value.
- `SET PROPERTY <id> <value>` returned a property response on the test unit.
  This is a real controller write. Do not use exploratory or arbitrary writes.
  Home Assistant must restrict writes to reviewed IDs, verify the device's
  reported bounds, require explicit user intent and preserve a rollback path.
- `MEASUREMENTS` returned 28 lines on the tested unit, with values and units.
  The line order is unit/profile-specific; numeric positions alone are not a
  verified semantic sensor map.

The test session read a catalogue of 277 named properties. A temperature scale
of raw tenths was observed for selected properties with larger ranges, but
scaling must be established per property and firmware. Do not infer units from
range alone.

## Home Assistant integration status

A side-effect-free `GET PROPERTY` response has now been observed on this test
unit. This new research finding **does not mean the existing Home Assistant
number entities use it**: the current experimental controls document describes
their values as the last acknowledged user command, not an independent live
read. Check the actual integration version before relying on live readback.

The tested controller's measurements were not independently compared against
every physical display channel. The USB line order should therefore not be
presented as a validated 28-sensor profile without a channel-by-channel
comparison. Use a single serial polling owner and the persistent
`/dev/serial/by-id/` path where the host provides one.

## Safety and data handling

The service interface includes operations beyond passive monitoring, including
configuration writes and file-management commands. Keep research tooling
read-only by default. Never expose a raw command endpoint to a network, run
firmware or storage commands, or write network settings. Back up the controller
and verify a reversible, individually reviewed change on the physical unit
before proposing any Home Assistant write support.

Raw controller files can contain configuration, operating history and
installation-specific information. Do not publish `objects.dat`,
`objects.ini`, measurement/trend logs, alarm/error logs or display files from
a live installation.
