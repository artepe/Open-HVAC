# Ouman EH-800B · USB tests and firmware status

One EH-800B running V3.1.3 reported FreeRTOS V5.2.0 and 14 tasks. The
30 December 2026 run used the service Mini-USB port on macOS and simulated
heating. It checked the controller's responses and stored files. There
was no independent measurement of valve travel or temperature.

## What you can do

| Task | Tool | Limit |
| --- | --- | --- |
| [Read an L1 project](../../../tools/eh800/README.md#start-with-a-snapshot) | `eh800-l1 capture` | Reads the curve, schedule and trend subset. Keep it private. |
| [Edit a curve or weekly program](../../../tools/eh800/README.md#review-and-compile-offline) | `eh800-l1 build` | Produces a local project, replay and C99 model. Weekly files stay offline. |
| [Change one point](../../../tools/eh800/README.md#check-a-controller-or-apply-one-point) | `eh800-l1 check` and `apply` | Only `apply` writes to flash. Requires the matching unit, original values and exact confirmation. |
| [Inspect a valve trace](../../../tools/eh800/README.md#observe-the-valve-and-compare-a-pi-model) | `eh800-pi` | Read-only measurements or CSV replay. The PI estimate has no motor or calibration model. |
| [Edit display graphics](../../../tools/eh800/README.md#edit-display-files-locally) | `eh800-display` | Uses local, unpadded B2 files and optional font and language files. Saves locally. |
| [Compare a complete export](../../../tools/eh800/README.md#verify-an-extended-usb-export-offline) | `eh800-verify` | Rebuilds the 33 observed USB files in memory, retaining unknown fields. |

Run these commands through `python advanced.py` from the current source
tree. See the [tool guide](../../../tools/eh800/README.md) for arguments.
The separate [Home Assistant integration](../../EH800B_USB.md) exposes 15 L1
settings. The counts below describe bench coverage. They do not expand
the Home Assistant controls.

## Verified changes

**A restored setting does not establish a safe physical position.** After a
temporary change of manual position 92, the immediate position reading was
unchanged. Several minutes later the trend showed a rise of about 49
percentage points with nearly the same supply target. Mode and motor
direction stayed unchanged. The cause remains open. See the
[PID and valve notes](../../PID_KNOWN_ISSUES.md).

Each of the 120 distinct numeric settings below was changed, read back
and restored individually. The final settings export confirmed the
original value of every tested setting. Three unrelated hourly fields
(29, 31 and 32) advanced during the session. The table includes the 29
Advanced heating settings. It overlaps with [earlier tests](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/bench/README.md#eh-800b).
Other writes may have side effects even if the original value is restored.

| Group | Count | Property IDs, inclusive ranges |
| --- | ---: | --- |
| Display contrast, L1 limits and tuning | 6 | 53–58 |
| L1 curve coordinates | 16 | 61–76 |
| Other L1 settings | 33 | 79, 81–93, 95–96, 102–103, 106–111, 115–118, 126–127, 134, 138–139 |
| L2 settings with the second circuit disabled | 60 | 141–145, 148–164, 166, 168–178, 180, 182–184, 189–190, 193–205, 213–216, 221, 225–226 |
| Inactive hybrid options | 5 | 410–411, 413–415 |

- One L1 supply point (67) changed only byte 2536 of `objects.dat`.
  Property 84 gave no valid direct acknowledgment. Separate reads of
  `objects.ini` and `objects.dat` confirmed both changes for 84, with only
  byte 2676 changing in the binary file. A missing reply can still mean
  the new value was stored. Never repeat an uncertain write.
- Temporary replacements of seven backgrounds, ten icons and the start
  image were read back by USB. The original 18 files were restored with
  identical bytes and lengths. LCD refresh and startup display were not
  observed. The controller stayed powered.
- A single L2 label change exposed a problem with padding already stored
  in `suomi.edt`. Restoring the original file required a separate recovery
  step. Twelve readable names matched afterwards. One pre-existing name
  contained only padding and its panel appearance remains unknown.
- A modified 400-byte weekly program occupied 512 bytes under a temporary
  name because the controller kept the XModem block padding. Both active
  schedules stayed unchanged. Date, weekday and clock commands echoed the
  running clock. No factory reset or software update was attempted.
- A separate simulated peer covered 228 numeric settings, 13 names and
  18 images. Seven values needed synthetic starting points. Another 41
  distinct IDs lacked a usable adjustment range. These counts overlap
  with the USB tests.

The [USB layout reference](../../EH800B_USB_PROTOCOL.md#observed-binary-layouts)
explains the 277 records, the duplicate ID 388 and the trend ring. The
276 distinct exported IDs plus 26 additional IDs in the earlier catalogue
give 302 known property numbers. A byte match for all 256,671 exported
bytes establishes file preservation only. Some fields are copied verbatim.

## Firmware and hardware

The service file list contained settings, schedules, logs and display
resources. It contained no executable image. USB help describes
`FIRMWARE` as an update command. It gives no procedure to read back
the installed program. The command was not run. The exported C99 code
models selected behaviour offline and cannot be flashed to this device.

A board photo showed 25 leads on each side of the main package, with
its marking hidden by a test sticker. A separate motor-board photo
showed a 28-lead package with an unreadable marking. Neither the package
sizes nor USB ID `EB03:0920` identify the processor. The manufacturer,
part number and board revision are unconfirmed.

[Ouman's V3.1.3 manual, page 60](https://ouman.fi/wp-content/uploads/2021/11/XM1198B_EH-800-kayttoohje_v.3.1.3_FIN_PRINT.pdf#page=60)
mentions USB software updates. The [product page](https://ouman.fi/tuote/ouman-eh-800-ja-eh-800b/),
[downloads](https://ouman.fi/downloads/) and [software directory](https://ouflextool.ouman.net/downloads/Info/)
checked on 30 December 2026 did not list an EH-800B V3.1.3 firmware
package. The [EH controller templates](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/EH-Controllers/)
cover the EH-105 and EH-203. The model-specific next source is
[Ouman service](https://ouman.fi/usein-kysyttya-eh-800-ja-eh-800b-tuotteisiin-liittyen/).
Ask separately about a resource recovery set, a compatible controller
image, hardware revision, integrity checks and recovery instructions.
Keep original vendor files, raw USB captures and board photos private.
