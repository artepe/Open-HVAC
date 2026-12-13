# Ouman controller validation

This document summarizes physical bench observations for specific controller and firmware configurations. It is not a comprehensive compatibility or production certification.

## Ouflex EK1

Native RPC was used to inspect the application structure, object catalogue, live properties and panel menus. Selected scalar changes were followed by readback and restoration. Modbus TCP timed out during this session; earlier successful Modbus reads belong to a separate test run.

For signal tracing, match the application, block, port and complete object/property/index reference. Distinguish current values from configuration values. See the [offline connection analyzer](../ouflex/offline/README.md).

The bench had no physical sensors connected. Export decoding does not establish sensor accuracy or complete physical control behavior. Object creation and deletion were not tested. Display image checks used an emulator; physical installation and panel recovery remain unverified.

## EH-800B

USB service-port tests covered controller detection, measurements, parameter inspection and selected changes followed by readback and restoration. Display text was changed and restored; background image data was read and converted for viewing. Image writing on physical hardware is not established by that read test.

Preserve parameter section order, including repeated identifiers. Check the unit and scaling against the controller before using an exported setting. Measurements were not independently calibrated. See the [legacy release limitations](../../STABLE_RELEASE_v0.1.2.md).

## Local verification tools

Keep device-specific exports outside the public repository. Run these tools locally with Python 3.9 or later:

```sh
python3 ouman_counts.py ouflex /path/to/all_properties_decoded.csv
python3 ouman_counts.py eh800b /path/to/objects.ini.txt
python3 -m unittest test_ouman_counts
```

The Ouflex reader expects UTF-8 CSV with decimal object and property columns and a kind column. The EH-800B reader recognizes numeric section identifiers and signed integer bounds in Latin-1 text. Counts describe the contents of the local export, not the number of physically verified functions.

Before writing, confirm controller identity, firmware, access rights, scaling and operating limits. Preserve original values and a recovery plan. Do not infer universal compatibility or automatic rollback from an isolated successful test.
