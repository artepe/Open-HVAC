# Bench tests

What I've tested on real controllers, and what I haven't.

## Ouflex EK1

- Over native RPC I read the application structure, the object list, live property values and the panel menus. I changed some single values, read them back and set them back.
- Modbus TCP point and calendar reads worked in an earlier session. In the RPC session Modbus timed out.
- No sensors were connected, so readings say nothing about sensor accuracy.
- I didn't test creating or deleting objects. Display images were only checked in an emulator.

## EH-800B

- Over the service USB port: detection, `MEASUREMENTS`, reading all parameters, and changing some settings with readback and restore.
- I changed a display text and changed it back. Background images were read and converted, but not written back on hardware.
- Measurements weren't checked against a reference thermometer.

## Counting exported records

`ouman_counts.py` counts records in a local export without printing names or values. Useful for checking that an export is complete before you compare it with anything.

```sh
python3 ouman_counts.py ouflex /path/to/all_properties_decoded.csv
python3 ouman_counts.py eh800b /path/to/objects.ini.txt
python3 -m unittest test_ouman_counts
```

The Ouflex input is UTF-8 CSV with `object`, `property` and `kind` columns. The EH-800B input is `objects.ini` from the controller (Latin-1). Keep exports out of the repository.
