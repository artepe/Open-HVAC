# Ouflex reverse engineering findings

**Scope:** Ouflex EK1 bench controller at 192.168.77.10, platform 1.8.6, device package 2.3.3; observations dated 2026-12-12. The bench had no sensors connected. This is a protocol/data-model investigation, not a complete firmware teardown or a field validation of heating control.

## Executive summary

- The controller's observed local service is ONC RPC (SunRPC) over TCP with record marking and XDR, not Modbus TCP. Ouflex can expose Modbus for a separately configured application/gateway, but that is a different interface and its point map is application-specific.
- Property reads, writes, persistence, notifications and many object types were analyzed. A small set of reversible settings writes was verified on the bench.
- The complete controller object inventory and application block/pin graph were captured. This describes configuration and wiring, not every function's runtime algorithm.
- Create/delete operations, complete firmware disassembly, and some rare property semantics remain open. “100% reverse engineered” would therefore be inaccurate.
- The display splash investigation found the “STARTING” bitmap embedded in UI.bin version 2.3.2. A Raksense pixel-plane patch was emulated against that image, but it was not installed on a physical display. The Ouflex M updater uses a whole UI BIN and requires display programming mode/restart; a resource patch alone is not an installable vendor update.

## Bench identity and evidence boundary

The connected controller reported device package `2.3.3` in `/ftp/deviceversion.txt`, platform software `1.8.6` in `/root/Device/version/swversion.txt` (build time 2016-01-18), and application `Ouflex_EK1_1_1_2` / EK01. The user's display-version observation of 2.3.2 was not independently read back: the display-version object returned unavailable.

The physical controller reads and reversible writes described below were performed on the bench. No claim is made that the same point map or control behavior applies to another Ouflex application, firmware or site.

## Transport and RPC map

ONC RPC is record-marked over TCP. The portmapper (program 100000, procedure 3) resolves dynamically assigned ports. Two private programs were observed:

| Program | Procedure | Observed role |
|---|---:|---|
| `0x2000000B` PLATFORM | 1–2 | create/delete object; not tested |
| `0x2000000B` PLATFORM | 3 | object list; a non-null argument crashed platform 1.8.6 and triggered watchdog recovery |
| `0x2000000B` PLATFORM | 4–5 | read/write property |
| `0x2000000B` PLATFORM | 6–7 | register/unregister listener |
| `0x2000000B` PLATFORM | 8–13 | callback/alarm acknowledgement, notify, COV subscription and value-change operations |
| `0x2000000B` PLATFORM | 14–15 | debug level/message |
| `0x20000004` DEVICE | 5 | download file |
| `0x20000004` DEVICE | 9 | list directory |

Procedures 6, 7, 11 and 12 returned success on the live bench unit and left it running. The RPC framing was recovered using Ouman's `DeviceFileTransferWrapper.dll`. The specific read/write request layouts and XDR details are recorded in the accompanying research artifacts; they should not be treated as a supported public API.

**Stability warning:** do not call PLATFORM procedure 3 with an argument on platform 1.8.6. It crashed the RPC service; the controller watchdog rebooted it and Ethernet was unavailable for about 80 seconds before recovery.

## Property model and data types

PLATFORM procedure 4 reads a property; procedure 5 writes it at priority 16. The inspected scalar wire types include bool/unsigned integers, signed integers, float, double, string and enum. Compound values observed include object references, present-value/range structures, descriptors, weekly schedules, key/display definitions, limit arrays and alarm/limit tables.

On this controller, menu settings that looked like enumerations were encoded as float (dtype 8). A write using enum dtype 29 against one such setting was rejected with application status 4. Never infer a wire type from the UI label: read and validate the point's actual type first.

The controller returns string buffers with four trailing bytes beyond the declared text length. Those bytes are not part of the string and may contain uninitialized memory; discard them.

## Inventory and application graph

The bench capture contains:

- 1,444 object IDs and 8,513 object-property reads, including empty/error/compound properties.
- 1,308 named live points with value, unit or description data.
- 457 panel menu rows across 64 menus (242 settings, 132 measurements, plus other menu rows).
- 199 object files downloaded with SHA-256 manifest.
- 18 applications, 211 primitive blocks and 2,092 pins in `applications.xml`; 1,689 pins have object IDs, mapped to 1,279 unique objects.
- Decoded input wiring and menu-reference graph, including 21 input-source links and 65 menus with 396 reference targets.

The bench had no sensors connected: input UI 1–15 read -50 °C and outputs AO 1–5 read 0%. Example configured values included heating supply setpoint 47.5 °C, heating curve area 150, I-time 75, DHW setpoint 56 °C and DHW P/I values 70/18. These are configuration snapshots, not evidence of live heating performance.

## Writes verified on the bench

The following settings were changed and restored, with immediate readback and object-file comparison:

| Setting | Object/property | Trial | Result |
|---|---|---|---|
| DHW setpoint | 9240626/85, float | 56.0 → 56.5 | Read back 56.5; restored; object file byte-identical to original |
| DHW I-time | 9044016/85, float | 18 → 19 | Read back 19; restored; object file byte-identical |
| DHW P-band | 9044015/85, float | 70 → 71 | Read back 71; restored; object file byte-identical |
| Motor type selection | 9240632/85, float | 0 → 1 | Read back 1; restored |
| Same motor selection using enum dtype | 9240632/85 | attempted enum 29 | Rejected with status 4; demonstrates type mismatch handling |

A successful property write persisted to the object file immediately and read back immediately. This proves storage/readback behavior; it does not prove that every HMI screen, application block or display cache refreshes immediately. A controller/display restart may still be needed for some consumers to reload a change. Do not equate protocol readback with immediate UI refresh.

These are bench observations, not a blanket recommendation to write arbitrary properties on an operating heating controller.

## Ouflex naming, Modbus and tool findings

The Finnish Ouflex manual describes local naming with the selector and application creation/transfer, but the reviewed public manual does not define a remote LCD text-write register or RPC. The Ounet XML's `point/@name` is a network-description field; editing it does not demonstrate that the LCD name changes. A numeric L1 supply-water point (1-based register 203 / PDU 202, S32, one decimal in the analyzed map) is a measurement, not a text field or naming route.

A site-specific Ouflex application determines its Modbus point map. Do not scan all 65,535 registers or assume a generic point map. The separate Ouflex Tool work adds a local read-oriented workflow and carefully constrained mapped Modbus operations; its test suite uses a simulator and is not physical-device validation. A fresh network run that returned EPERM did not establish whether ports 21, 502–505 were open or closed. The feature-branch report records these evidence limits and tool test results: [Issue 34 findings](ISSUE34.md).

## Display splash: 2.3.2 investigation

The Ouflex M `DeviceUpdate_v2.3.2.zip` contains `swversions/Binaries/UI.bin`, with SHA-256 `5facee8919e5545cbdfc84323708fb8a70699a3870c345394afcac94593e9a92` and marker `VER_2.3.2_END`. The “STARTING” 240×64, 4-bit bitmap is embedded at file offset `0x624c`; it is not an external `start.bmp` asset in this image.

A Raksense replacement bitmap and a pixel-plane-only patch were made for analysis. The original, Raksense and gray splash were emulated through the 2.3.2 UI binary's resource opener and BMP reader, verifying 15,360 pixels for each. **The modified image was not flashed to a physical panel.** Ouman's updater selects a complete BIN, enters display programming mode (OK+ESC), updates the UI card and restarts the device. A standalone patched bitmap/pixel segment is not a validated updater package and must not be flashed as if it were one.

This explains why a display change may require a restart/reload to appear. The specific user's physical display still showed “Starting” after an earlier attempted change; no successful physical-panel Raksense update is claimed here.

## What remains incomplete

- PLATFORM object create/delete procedures 1 and 2 were not tested: an incorrect call may corrupt the object store and require vendor recovery.
- Full `app_A.bin` firmware disassembly and all runtime algorithms were not completed.
- Exact meanings of roughly 25 uncommon numbered properties remain unresolved.
- The physical 2.3.2 display image change, hardware end-to-end testing of the local Ouflex Tool, and generalization to other Ouflex models/applications remain unverified.

## Local research artifacts

The original bench capture and decoded files are local research artifacts and are not all committed to this repository. Key artifact groups include raw RPC reads, decoded property CSV/JSON, menu points, control graph, application catalog, device-file tree and reversible write snapshots. Do not publish raw captures containing live network or site-sensitive data without review.
