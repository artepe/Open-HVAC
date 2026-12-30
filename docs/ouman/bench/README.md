# Bench tests

What I've tested on real controllers, and what I haven't.

## Ouflex EK1

Native RPC was used to inspect the application structure, object catalogue, live properties and panel menus. Selected scalar changes were followed by readback and restoration. With EK1, Modbus TCP answered only unit id 9 on port 502; earlier timeouts came from probing unit 1. The factory application uses unit id 1; see the [2026-12-22 update](../ouflex/research/STATUS-2026-12-22.md). A setpoint write through Modbus FC16 was read back over both Modbus and RPC and restored.

On 28 December 2026 EK1 and the factory application were sent to the unit over the network with the experimental [application loader](../ouflex/loader/README.md), and outputs AO 1–5, R1 and R2 were switched by hand. The unit now runs EK1 with [our own settings and one changed wire](../ouflex/research/STATUS-2026-12-28.md#own-changes-to-ek1). No voltages or contacts were measured. See the [2026-12-28 update](../ouflex/research/STATUS-2026-12-28.md).

For signal tracing, match the application, block, port and complete object/property/index reference. Distinguish current values from configuration values. See the [offline connection analyzer](../ouflex/offline/README.md).

The bench had no physical sensors connected. Export decoding does not establish sensor accuracy or complete physical control behavior. Object creation and deletion were not tested. A custom start image was installed on the integrated display with the manufacturer's display update procedure. The operator confirmed the image after a power cycle. Recovery with the vendor firmware file uses the same steps but has not been run. See the [display notes](../ouflex/display/README.md) and the [interim status](../ouflex/research/STATUS-2026-12-14.md).

## EH-800B

Firmware V3.1.3, over the service USB port, December 2026:

- Detection, `MEASUREMENTS`, the clock and network commands, the hidden `GET` and `SET` commands, and all 302 property numbers.
- Numeric settings written, read back and set back: 201 ordinary settings and 65 mode, relay and sensor-type settings. Eight settings that already held a value outside their own range were left alone, because any write would have clamped them. Property 84 replied too slowly for the test.
- Text settings, and the file commands (`LIST`, `TYPE`, `UPLOAD`, `DOWNLOAD`, `RENAME`, `DELETE`) on a test file.
- PID writes and a supply water step test, see [PID_KNOWN_ISSUES.md](../../PID_KNOWN_ISSUES.md).
- All 18 B2 images decoded. USB readback verified a temporary change and exact restoration on all seven menu backgrounds, ten icons and the start image on 30 December. LCD refresh was not observed.
- Not tested: `FORMAT`, `FIRMWARE` and `PTESTER`. Measurements weren't checked against a reference thermometer.

A separate 30 December run on an EH-800B test setup exercised 120 distinct
numeric settings, including all 29 in the Advanced heating list and 91
others. These counts overlap with the earlier bench tests above. Each
temporary change was verified and restored individually. Both settings
exports confirmed the change and restoration of property 84 despite the
missing direct acknowledgments. A final export verified all 120 initial
values again. The only other differences from the initial settings
export were three hourly fields (29, 31 and 32). The manual position point
was tested without switching the mode or motor direction. Equal reported
valve positions just before and after the write do not establish mechanical
position or rule out later calibration. Several minutes later the trend
recorded a rise of about 49 percentage points while the reported supply
target remained nearly constant. Subsequent read-only sampling showed
the indicated position decreasing. The original property values were
verified separately. The test did not determine the cause of the motion.
See the valve notes above.

A single-property L1 project change also matched the predicted byte of
objects.dat. A 400-byte weekly program was sent only under a new temporary
name and occupied 512 bytes. The original schedule was unchanged. The clock
commands acknowledged the running date, weekday and time. A one-word L2
name was restored but the padded text file required separate recovery.
An offline Service Pro test used a simulated peer for 228 numeric settings,
13 names and 18 images. These counts overlap with the physical tests.

See the [tested property IDs and firmware status](../eh800b/README.md) and [USB protocol reference](../../EH800B_USB_PROTOCOL.md).

## C203

Application 1.5.4 on Ouflex C 4.3.4, December 2026:

- Modbus RTU through the ESP32-S3 bridge: 763 of 764 points in one full pass, no timeouts or CRC errors. Details in the [C203 guide](../../../tools/service_pro/c203/README.md#validation).
- COM5 Mini-USB: 749 of 749 mapped points; 348 of 349 settings matched the Modbus read. Details in [USB.md](../../../tools/service_pro/c203/USB.md).
- Setting writes use FC16 over Modbus and `SETVALUE` over USB, the same console command verified on the S203.

## S203

S203 16M, application 3.0.10 on Ouflex C 5.1.30, over Mini-USB:

- All 640 mapped points read without errors.
- `SETVALUE` and `SETVALUESTRUCT` writes on real and enumerated settings, out-of-range rejection by the controller, readback and restore; 314 settings compared before and after with no differences. Details in [USB.md](../../../tools/service_pro/s203/USB.md).

## EH-203

Native RS-232, December 2026. One unit with firmware 2.16, build `Sep 16 10`, isolated from its loads and without sensors:

- All 88 mapped settings fields changed, read back twice and restored. 49 of them were tested one at a time on 27 December, with 98 writes, 844 reads and no timeouts.
- 11 settings are stored in two blocks. Writing one copy changes the other.
- Operating modes, relay 1 and 2 overrides, digital input roles and four routing bytes: the tested codes were accepted and restored.
- A relay schedule write of 14 events was acknowledged but not stored as sent, and three other blocks changed. Restoring the block cleared all four. With the last four slots empty, the four blocks held 16 events.
- Heating and DHW schedules: all 14 times and types in each block stored and restored.
- Direct writes to the L1, L2 and DHW drives were rejected.
- The clock and the weekday were set. Night reductions and relay events written over RS-232 were carried out at their minute. A DHW boost started, but its "off" event did not end it.
- Outdoor and room temperatures were [given over RS-232](../eh203/2.16/bus-measurements-20261227.md), and the heating curves were followed from −40 to 35 °C.
- One routing test made the controller restart 15 times, until the routing block was put back. The settings written before that were still there.
- Not tested: physical outputs, setting ranges, real sensors and storage over a long power cut.

One unit with firmware 2.18: 71 blocks read in three passes, and the L1 room setting changed and restored.

Details are in the [write status by block](../eh203/README.md#write-status-by-block), the [write report](../eh203/2.16/writes-20261227.md) and the [2.18 report](../EH203_RS232.md).

## Counting exported records

`ouman_counts.py` counts records in a local export without printing names or values. Useful for checking that an export is complete before you compare it with anything.

```sh
python3 ouman_counts.py ouflex /path/to/all_properties_decoded.csv
python3 ouman_counts.py eh800b /path/to/objects.ini.txt
python3 -m unittest test_ouman_counts
```

The Ouflex input is UTF-8 CSV with `object`, `property` and `kind` columns. The EH-800B input is `objects.ini` from the controller (Latin-1). Keep exports out of the repository.
