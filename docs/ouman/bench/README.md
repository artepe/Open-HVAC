# Bench tests

What I've tested on real controllers, and what I haven't.

## Ouflex EK1

Native RPC was used to inspect the application structure, object catalogue, live properties and panel menus. Selected scalar changes were followed by readback and restoration. Modbus TCP answers only unit id 9 on port 502; earlier timeouts came from probing unit 1. A setpoint write through Modbus FC16 was read back over both Modbus and RPC and restored.

For signal tracing, match the application, block, port and complete object/property/index reference. Distinguish current values from configuration values. See the [offline connection analyzer](../ouflex/offline/README.md).

The bench had no physical sensors connected. Export decoding does not establish sensor accuracy or complete physical control behavior. Object creation and deletion were not tested. A custom start image was installed on the integrated display with the manufacturer's display update procedure. The operator confirmed the image after a power cycle. Recovery with the vendor firmware file uses the same steps but has not been run. See the [display notes](../ouflex/display/README.md) and the [interim status](../ouflex/research/STATUS-2026-12-14.md).

## EH-800B

Firmware V3.1.3, over the service USB port, December 2026:

- Detection, `MEASUREMENTS`, the clock and network commands, the hidden `GET` and `SET` commands, and all 302 property numbers.
- Numeric settings written, read back and set back: 201 ordinary settings and 65 mode, relay and sensor-type settings. Eight settings that already held a value outside their own range were left alone, because any write would have clamped them. Property 84 replied too slowly for the test.
- Text settings, and the file commands (`LIST`, `TYPE`, `UPLOAD`, `DOWNLOAD`, `RENAME`, `DELETE`) on a test file.
- PID writes and a supply water step test, see [PID_KNOWN_ISSUES.md](../../PID_KNOWN_ISSUES.md).
- Display images were read and decoded. Writing them back hasn't been tested.
- Not tested: `FORMAT`, `FIRMWARE` and `PTESTER`. Measurements weren't checked against a reference thermometer.

The details are in [EH800B_USB_PROTOCOL.md](../../EH800B_USB_PROTOCOL.md).

## Counting exported records

`ouman_counts.py` counts records in a local export without printing names or values. Useful for checking that an export is complete before you compare it with anything.

```sh
python3 ouman_counts.py ouflex /path/to/all_properties_decoded.csv
python3 ouman_counts.py eh800b /path/to/objects.ini.txt
python3 -m unittest test_ouman_counts
```

The Ouflex input is UTF-8 CSV with `object`, `property` and `kind` columns. The EH-800B input is `objects.ini` from the controller (Latin-1). Keep exports out of the repository.
