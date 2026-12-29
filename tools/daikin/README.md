# Daikin EWYE-CZ alarm recorder

Experimental command line tool for a **two-circuit EWYE-CZ running OPTEON with R454C and metric units**, such as an EWYE070CZP-A2. Only simulated replies have been tested. There is no Home Assistant integration for this profile.

The recorder reads the current alarm words, tracks changes and records operating conditions in CSV. It never writes registers or acknowledges alarms. It cannot retrieve events from the panel's historical log.

## Try it offline

From the repository root with Python 3.10 or later:

```sh
python3 -m tools.daikin --demo
python3 -m tools.daikin --demo --csv ../demo.ewye.csv
```

The example shows defrost, a low pressure ratio observed on both circuits during one scan and a later water flow alarm. It uses synthetic data. Each row is marked `demo`. Output files are created once and never overwritten.

## First connection

1. Confirm the application, two circuits, R454C, **metric units** and Modbus station address on the controller. Register 201 must report 7 (POL468). This checks the family only. A different application can use the same hardware.
2. Use a commissioned local interface. For RTU, use a dedicated segment **without another master**. Checking for traffic before the first request cannot detect every intermittent master. If a BMS is polling that port, use the existing BMS or a separately enabled TCP interface. Keep Modbus off the public internet.
3. Read one scan and compare inlet and outlet temperatures, operating state and active alarms to the panel. Stop if anything disagrees. Do not rely on this tool for protection or alarm delivery.

For **RTU**, install the repository's serial dependency and replace the example values with the device and settings from page 22 of the controller. The example is not a statement of factory defaults. Page 22.01 displays baud divided by 100. For parity use E, O or N for even, odd or none.

```sh
python3 -m pip install pyserial==3.5
python3 -m tools.daikin --device /dev/ttyUSB0 --unit 1 --baud 19200 --parity E --stop-bits 1
```

For **TCP**, the Ethernet option must be enabled or a dedicated gateway must be available. The port defaults to 502. Replace the example address and unit ID.

```sh
python3 -m tools.daikin --host 192.0.2.10 --unit 1
```

## Capture a fault

After confirming the first scan, add the following options to the same command:

```text
--count 0 --interval 5 --csv ../unit1.ewye.csv
```

Press Ctrl+C to stop. Use a separate file for each machine, with clocks synchronized if comparing machines. Keep site recordings outside this repository. Add `--pump` only if the drive speed and differential pressure registers are available. The pump request is a command state. Neither speed nor pressure drop is a measured flow rate.

Each scan reads FC03 blocks sequentially with 100 ms pacing. A normal scan takes at least 1.4 seconds plus communication time. The interval is an additional wait **after** each scan. A read error stops the run and retains previous complete rows. A failed scan cannot clear an alarm.

* `start_utc` and `end_utc` bound each scan using the computer clock. The first row is a baseline. Its active alarms may predate the recording.
* `appeared` and `cleared` describe changes between complete scans. For example, `C1 Low pressure ratio [398.8]` identifies register 398, bit 8. Alarms seen together cannot be ordered within a scan. Short events can be missed.
* The `raw_*` columns preserve all twelve unsigned alarm words. Unknown bits stay visible. A fault and a communication failure have different bits.
* `status` is 1 off, 2 starting, 3 running, 4 preparing to stop or 5 service. Circuit states are 0 off, 1 preopening, 2 running or 3 pumping down. Mode 2 is cooling and 3 heating. Capacity and RLA are percentages.
* The map does not provide refrigerant pressures, actual compressor RPM, measured flow or detailed inverter trips. Compare with the panel, drive logs and independent measurements before assigning a cause.

## Map and tests

The [Daikin Modbus guide D-EIGOC00201-25_01EN](https://www.daikinapplied.uk/hubfs/portale-documentale/D_EIGOC00201_25_01EN_SIC_454C.pdf) lists holding registers in section 5 and alarm bits in Annex A. Only the R454C column is interpreted. The guide starts at register 1 but gives no request frame. By default 1 is subtracted from the printed address to form the protocol offset. Use `--base 0` only if your verified mapping uses the printed number as the offset. The [operating manual](https://my.daikin.eu/content/dam/document-library/operation-manuals/as/air-cooled-chiller/ewye-czn/EWYE-CZN.EWYE-CZP_Operation%20manual_D-EOMHP01812-24_01_English.pdf) describes the connection settings in section 3.25.

Run `python3 -m pytest -q tests/test_daikin.py` with the development dependencies installed. Hardware reports should identify the model, application version, address convention and which readings agreed with the panel. Remove site identifiers.
