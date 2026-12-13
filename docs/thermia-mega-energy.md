# Thermia Mega and Mega Eco electricity monitoring

Requires Genesis 14.00 and the Current limiter accessory. Check the installed
meter and its wiring before interpreting consumption. This is measured circuit
power, not heat output or COP. Other firmware including 9.01 is rejected.
Offline tested only. Compare readings against the meter before using statistics.
Phase power is signed. Verify direction and missing sensor codes locally. A zero reading does not prove that the accessory is present.

Run from the repository root with Python 3, replacing the example host and BMS unit.

    python3 tools/thermia_meter.py 192.0.2.10 --unit 1

One JSON line contains phase currents (A), phase-neutral and line-line voltages
(V), phase powers and their sum (W), a meter reading and cumulative energy (kWh).
A communication or version error exits nonzero without emitting a sample.

[Manufacturer protocol ACME01UG0702](https://www.thermia.fi/media/mgxiv3f0/modbus_mega_genesis_14_x029058en.pdf#page=37),
pages 15 and 37. FC04 offsets 69–81 and 83–84 are separate reads.
Offset 82 is comfort mode. The cumulative value uses the low word first
and tenths of a kWh. Do not add the independent offset 81 reading to it.

## Optional Home Assistant example

Copy thermia_meter.py and thermia_readonly.py together to /config/thermia/.
Requires python3 and network access from the Home Assistant runtime.
Merge these entries into the existing configuration and adjust the command.
The template reuses the same poll. Check the configuration before restarting.
This example has not been run in Home Assistant.

```yaml
command_line:
  - sensor:
      name: Thermia Meter Power
      command: "python3 /config/thermia/thermia_meter.py 192.0.2.10 --unit 1"
      scan_interval: 60
      command_timeout: 20
      value_template: "{{ value_json.power_w }}"
      unit_of_measurement: W
      device_class: power
      state_class: measurement
      json_attributes:
        - total_kwh
        - meter_kwh
        - l1_a
        - l2_a
        - l3_a
        - l1_neutral_v
        - l2_neutral_v
        - l3_neutral_v
        - l1_l2_v
        - l2_l3_v
        - l3_l1_v
        - l1_w
        - l2_w
        - l3_w

template:
  - sensor:
      - name: Thermia Meter Energy
        unit_of_measurement: kWh
        device_class: energy
        state_class: total_increasing
        availability: "{{ is_number(state_attr('sensor.thermia_meter_power', 'total_kwh')) }}"
        state: "{{ state_attr('sensor.thermia_meter_power', 'total_kwh') }}"
```

Check the generated entity ID if the name already exists. Failed commands
can leave a previous reading visible. Monitor sample freshness separately.

## Compatibility and implementation references

- [CJNE/pythermiagenesis register map](https://github.com/CJNE/pythermiagenesis/blob/74400ad/pythermiagenesis/const.py)
  agrees on offsets, low word first and scale 10, but marks these inputs
  unavailable on Mega. The manufacturer lists them for the accessory.
  Version detection alone cannot confirm hardware support.
- [Niels Basjes Genesis 13 schema](https://github.com/nielsbasjes/modbus-devices/blob/5bb8867/modbus-device-thermia-genesis/ThermiaGenesis13.yaml)
  uses signed phase watts and signed offset 81. These are working assumptions
  for 14.00. Negative watts reduce the sum. Use only 83–84 for energy statistics.
- [CJNE Home Assistant sensor definitions](https://github.com/CJNE/thermiagenesis/blob/4359b6e/custom_components/thermiagenesis/const.py)
  use total_increasing for the cumulative sensor and disable it by default.

As a conservative local policy the reader rejects negative current or voltage,
32767 in a single-word field and an all-ones cumulative counter. These may
include legitimate boundary values. The checks cannot detect every missing
accessory or counter reset. Confirm measurements before enabling the example.
