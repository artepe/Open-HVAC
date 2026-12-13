# Ouman Ouflex and EH-800B bench results

The operator reports testing almost all features on both bench units. The December 2026 records below document specific checks. There was no complete feature checklist from which to calculate a pass rate.

## Ouflex EK1

Device package 2.3.3, platform 1.8.6. This bench run used the native RPC interface. Modbus TCP timed out during this session. The earlier Modbus results in the [project overview](../../../README.md) describe a separate run. Keep the two sets of identifiers separate when mapping points.

| Data set | Recorded coverage |
| --- | --- |
| Program | 18 applications, 211 blocks, 2,092 connections |
| Object catalogue | 1,444 objects and 8,513 distinct object/property pairs |
| Live points | 978 floats, 319 enumerations, 10 unsigned integers and one string |
| Panel | 457 menu rows across 64 menus |
| Control graph | 21 input source entries, 65 menu reference entries and 21 range entries |

### Interpret the property export

Of 8,513 rows, 2,762 were marked empty, 290 unavailable and 25 error. The remaining 5,436 rows include scalar and compound types. A decoded row establishes what the export contains. Physical sensor accuracy requires a separate comparison. The bench had no sensors connected.

For signal tracing, start with the [connection summary](../ouflex/offline/README.md). Match application, block and port before comparing the object, property and index. In the observed catalogue, property 77 identifies the name, 17 the units, 117 the description, 83 the present value and 85 the value. Preserve the distinction between 83 and 85. The property CSV has no index column, so its pair count cannot replace the connection triple count.

The bench notes record live change notifications and selected value changes followed by readback and restoration. Object creation and deletion were untested. Some metadata meanings remain unresolved. The display image check used an emulator. These results do not establish panel recovery or full physical control behavior.

## EH-800B

Firmware V3.1.3, USB CDC ACM. The USB service interface uses a text console. Keep its parameter identifiers separate from RS-485 register addresses.

| Check | Recorded result |
| --- | --- |
| Detection and telemetry | Controller detected and 28 measurements read |
| Parameter catalogue | 277 sections, 276 distinct numeric IDs, 270 sections with both numeric bounds |
| Temperature setting | A selected change was made and undone |
| Display text | A flash text change was read back and restored |
| Background image | Image data was read and converted for viewing |

Keep the original section order when reviewing a catalogue. Indexing the export by numeric ID alone would collapse two entries. Bounds can be incomplete after a serial transfer. Their presence does not establish that a setting is writable.

Temperature scaling varies by parameter. One room setpoint encoded 21.0 °C as 210, while other limits used whole degrees. Check the unit and scale for each channel before comparing readings. The 28 measurements were not all independently calibrated. See the [legacy release limitations](../../STABLE_RELEASE_v0.1.2.md) for channel decoding and rollback limitations.

## Reproduce the counts offline

Run with Python 3.9 or later from this directory. Keep controller exports outside the repository. The script opens local files for reading and outputs aggregate counts only.

```sh
python3 ouman_counts.py ouflex /path/to/all_properties_decoded.csv
python3 ouman_counts.py eh800b /path/to/objects.ini.txt
python3 -m unittest test_ouman_counts
```

The Ouflex reader expects UTF-8 CSV with decimal object and property columns and a kind column. It groups all kinds except empty, unavailable and error under other. Repeated pairs count once in pairs and once per occurrence in rows.

The EH-800B reader recognizes section headers such as `[Example]//12` and signed integer fields named `min_value` and `max_value`. It reads bytes as Latin-1 to preserve ASCII delimiters without depending on the language of the labels. It counts complete bound pairs without validating the ranges.
