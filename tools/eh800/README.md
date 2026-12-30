# EH-800B 3.1.3 L1 projects

See the [test report and firmware status](../../docs/ouman/eh800b/README.md)
for the scope of USB tests and the delayed valve position warning.

Use Open HVAC Advanced on macOS to read a private snapshot, view the five
points against the circuit's recorded targets and edit a
local project. Only the separate `apply` command can write to the controller.
It accepts one supply-temperature point. There is no firmware loader, schedule
uploader or bulk restore.

## Start with a snapshot

Use one USB owner. Pause other polling and identify the EH-800B service port
with `python -m serial.tools.list_ports -v`. Keep the destination outside Git.
Run from the folder containing `advanced.py` with Python 3.10+ and pyserial 3.5.

```sh
python advanced.py eh800-l1 capture --port PORT --out ~/eh800-visit --otr
open ~/eh800-visit/work/EH-800B.en.html
```

The optional OTR comparison checks common timestamps in the two exports.
The controller can take a sample between transfers. A failed transfer can
leave partial files. Use a new directory for the next capture. Device identity,
messages, codes and settings in raw files are private. The HTML contains
temperatures and times. Keep all generated files local.

## Review and compile offline

Each export produces two independent offline pages. Open one language at
a time. Edits stay in the active tab until you save them.

| View | English | Finnish |
| --- | --- | --- |
| Curve and weekly events | `EH-800B.en.html` | `EH-800B.html` |
| Display images | `Display.html` | `Nayttoeditori.html` |
| Valve comparison | `Valve.html` | `Vertailu.html` |

Select **Heating curve** or **Weekly schedule**. **Save project** downloads
the edited JSON to the computer. **Reset to recorded values** discards
the edits in that browser tab.

```sh
python advanced.py eh800-l1 build ~/eh800-visit/input --out ~/eh800-original
python advanced.py eh800-l1 build ~/eh800-visit/input --project ~/Downloads/EH800B-L1.json --out ~/eh800-review
```

Both commands are offline and require a new output directory. Review the
following files.

- `EH-800B.html` shows the original and proposed curves and absolute errors.
- `project.json` uses tenths of °C, including the actual five outdoor coordinates.
  Its source marker prevents accidental mixing of profiles. Original coordinates
  and limits stay fixed. Modified points must lie within the original water
  limits, be in whole degrees and form a non-increasing curve.
- `layout.json` preserves both occurrences of ID 388 and omits value fields.
- `report.json` lists raw changes, predicted value bytes at offsets in the
  settings file and replay statistics. These are file positions only.
- `replay.csv` separates measured supply, recorded target and calculated target.
  The replay only interpolates inside the curve and clips to the original
  limits. It omits missing inputs or targets. It cannot infer past parameter
  changes, sensor filtering, offsets, schedules, PI control or valve motion.
- `L1_week.tpg` is the 400-byte weekly file for offline comparison. Only raw
  levels 0 and 2 have been observed in this capture. Their control meanings
  remain unverified. A 128-byte-block USB transfer would store 512 bytes.
- `eh800_l1.h` is an independent C99 reference model for the base curve and
  weekly code lookup. It has no I/O. It is not installable on an EH-800B.

## Verify an extended USB export offline

The standard L1 capture reads a small subset. If you have the full local
export with the original 33 names and exact lengths, this separate check
rebuilds each observed file in memory and compares every byte.

```sh
python advanced.py eh800-verify ~/eh800-raw
```

The check reports the file-specific method, length and SHA-256 digest.
It never connects to a controller. Text payloads in the settings store,
display headers, unparsed translation lines, the trend column names and
the two font flags are preserved. Numeric words are reconstructed from
the companion INI. Glyph bitmaps, the index and repeated tail, weekly
events and the binary trend ring are reconstructed from parsed data.
Only the observed empty calendar, full history ring and service-file
layout are supported. The OTR comparison uses overlapping timestamps.

A byte match concerns the exported resources only. It cannot verify
unobserved state, execution semantics, a flash image or MCU compatibility.

## Edit display files locally

From a folder containing one or more original B2 files and optionally
smallfont.ehf and the five .lng files, run the following command.

```sh
python advanced.py eh800-display ~/eh800-raw --out ~/eh800-screen
open ~/eh800-screen/Display.html
```

The display editor is a separate offline command. It expects original
stored lengths without XModem block padding. Only the 18 known image names
are eligible. The editor can draw pixels, stamp text with the original
font, fit PNG/JPEG images to the screen and save a PNG preview or B2 copy.
It retains each original header and leaves unused row bits intact.
Strokes and imports stay in memory until downloaded. Store exports privately.

A B2 file has a .bmp extension but cannot be opened as an ordinary Windows
bitmap. The display editor does not send files to the controller. A plain
USB re-upload can permanently increase the stored length. See the USB
reference for the bench procedure and display name caveats.

## Observe the valve and compare a PI model

The optional monitoring command reads two valve percentages, the target
and measured L1 supply every ten seconds. It checks controller identity
and the three tuning values at both ends. Run one serial client at a time.
The sample count includes the first reading. A 13-sample session takes
approximately two minutes plus the identity checks.

```sh
python advanced.py eh800-pi ~/eh800-visit/input --port PORT --samples 13 --out ~/eh800-trace
open ~/eh800-trace/Valve.html
python advanced.py eh800-pi ~/eh800-visit/input --csv ~/eh800-trace/samples.csv --out ~/eh800-replay
```

The last command is offline. The CSV columns are elapsed seconds (start
at zero), calculated target and measured supply in Celsius, calculated
valve percentage and reported position. The input file needs this header.

```text
seconds,target_C,supply_C,calculated_percent,position_percent
```

The reference uses the P band and I time from the snapshot with D time
zero, following the definitions in [Ouman's manual, p. 54](https://ouman.fi/wp-content/uploads/2021/11/XM1198B_EH-800-kayttoohje_v.3.1.3_FIN_PRINT.pdf#page=54).
It starts with the reported valve position. Each interval adds the change
in supply error and the integral of the error divided by I time, scaled by
100 divided by the P band. Linear interpolation of error and continuous
motion are modeling choices. The estimate is unclipped. Differences use
percentage points and exclude the initialization sample. The generated
eh800_pi.h is an offline C99 reference.

This cannot determine whether the controller is calibrating, whether the
valve is attached or how far it actually moved. There is no model for
hardware limits, dead bands, motor pulses, safety handling or plant
dynamics. No new settings are sent. Do not induce a step to collect a trace.

## Check a controller or apply one point

```sh
python advanced.py eh800-l1 check ~/eh800-visit/input --port PORT
```

This reads the identity, curve type, five coordinate pairs and two supply
limits. It sends no changes. The model was observed on one EH-800B 3.1.3
with property 60 equal to 1. The tool rejects other profiles.

Only use the next command for an intended, supervised change on a matching
unit. It writes flash immediately and can affect real supply temperature.
Confirm the point and both raw values against the panel and the report.
The confirmation token is the three decimal integers from the single
change in `report.json`, joined with colons.

```sh
python advanced.py eh800-l1 apply ~/eh800-visit/input --project ~/eh800-review/project.json --port PORT --confirm ID:EXPECTED:REQUESTED
```

Changes to the week, multiple points, a different device, or stale readings
block the operation. Service Pro journals the intent, sends one setting and
reads it back separately. Consult `~/.openhvac/advanced/eh800/changes.jsonl`
and check the panel if confirmation is lost. Do not retry an uncertain write.
A later change, including restoration, needs a fresh matching snapshot.

See the [USB reference](../../docs/EH800B_USB_PROTOCOL.md) and
[Ouman's manual, pp. 6 and 30](https://ouman.fi/wp-content/uploads/2021/11/XM1198B_EH-800-kayttoohje_v.3.1.3_FIN_PRINT.pdf#page=30).
