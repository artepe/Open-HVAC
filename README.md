# Open-HVAC

Local tools for reading, monitoring and servicing Ouman controllers. The idea is to keep existing heating controls in service and connect them to Home Assistant or other local software, without replacing the controller.

Independent project, not affiliated with Ouman Oy.

| Controller | Interface | What you can use |
| --- | --- | --- |
| [EH-800B](#eh-800b) | USB CDC ACM | Home Assistant YAML integration, v0.1.2 |
| [Ouflex](#ouflex) | Modbus TCP and native RPC | Experimental Home Assistant integration and separate Python RPC client |
| [EH-201/V and EH-201/L](#eh-201v) | MODBUS-200 | Selected setpoint writes and separate native RS-232 reads for EH-201/V |
| [EH-203, A203, S203, C203](#203-family) | Modbus | Python register definitions and selected setpoint writes |

If you have one of these controllers and want to help, report your model, firmware and connection type in [Issues](https://github.com/artepe/Open-HVAC/issues). Start with reads. The [bench notes](docs/ouman/bench/README.md) cover the tests performed on real controllers.

## EH-800B

Copy [ouman_eh800](custom_components/ouman_eh800) into Home Assistant's `/config/custom_components/`. Follow the [USB setup guide](docs/STABLE_RELEASE_v0.1.2.md). Start with the sensor block in [configuration.example.yaml](configuration.example.yaml) and set the serial path for your host.

There are 28 measurement channels; some still have generic names. The optional number platform changes actual controller settings. There is no automatic rollback. Read the [PID and valve warning](docs/PID_KNOWN_ISSUES.md) first.

## Ouflex

[EK1 bench results and Python examples](docs/ouman/ouflex/README.md) cover alarm flags, delay fields, message history, calendar comparisons and heating loop behavior. The [read-only helpers](tools/outool/ek1.py) work with local data.

1. Copy [ouman_ouflex](custom_components/ouman_ouflex) into `/config/custom_components/` and restart Home Assistant.
2. Open Settings → Devices & services → Add integration. Search for Ouflex and enter the controller address, Modbus TCP port and unit ID.
3. Import the application map from a trusted local network or disable automatic FTP import and supply a normalized JSON map. Check units and values against the panel before changing a setting.

In version 0.3.0, mapped controls are enabled by default. Turn off writes in the integration options for monitoring only. FTP and Ounet XML maps are read-only.

For JSON maps, writable points need RW holding access, a source, numeric limits and a number, switch or select entity type. If you supply a write policy, it must match the controller identity and map digest, with verification for each point. Alarm acknowledgements and manual-mode registers are excluded.

Modbus point and calendar reads were observed in a bench session. Native RPC was exercised in a separate session. The Home Assistant integration requires Modbus TCP. The [RPC client](tools/outool/README.md) supports property reads and **scalar writes enabled by default**. For local exports use the [offline connection analyzer](docs/ouman/ouflex/offline/README.md).

## EH-201/V

The [native library](ouman_native) uses 4800 baud, 8N1. Native serial reads were observed on firmware 1.28; not all queried identifiers were supported. The [sanitized frames](tests/fixtures/ouman_eh201v/frames.json) cover identity, status and selected measurements. Native serial writes remain unverified. Use the MODBUS-200 path below for supported EH-201/V and EH-201/L settings. There is no Home Assistant component for this model here.

## 203 family

[ouman_203.py](ouman_203.py) has register tables for the EH-203 (through a MODBUS-200 interface) and for A203, S203 and C203 at the firmware versions in `VERSIONS`. Bring your own Modbus client. The tables are built from Ouman's Modbus documents and haven't been tried on hardware.

```python
from ouman_203 import eh203_profile

for point in eh203_profile("2.18c"):
    print(point.key, point.address - 1, point.decimals)
```

Addresses are stored one-based, as in Ouman's tables. Subtract one if your client uses zero-based offsets.

## Modbus setpoint writes

`write_setting` changes one setpoint. It checks that the controller currently holds the value you pass as `expected`, writes the new value and reads it back. The check and the write are separate requests. If a write times out or the readback differs, check the panel before trying again.

```python
from custom_components.ouman_ouflex.modbus import Client
from ouman_203 import write_setting

client = Client("192.168.1.50", unit=1)
write_setting(client, "EH-203", "2.18c", "l1_room_target", 21.5, expected=21.0)
```

| Model | Keys | Source |
| --- | --- | --- |
| EH-201/V | dhw_target | [MODBUS-200](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf), address 172 |
| EH-201/L | l1_room_target | MODBUS-200, address 143 |
| EH-203 | l1_room_target, l2_room_target, dhw_target | MODBUS-200, addresses 143, 148, 172 |
| A203 | l1_room_target, l2_room_target | [A203 2.0.2](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/A203/v202/A203_2.0.2_Modbus_fi-FI.pdf), entries 818, 905 |
| S203 | l1_room_target, l2_room_target | [S203 3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/S203%2016MBModbus_FI.pdf), entries 793, 713 |
| C203 | l1_room_target, l2_room_target | [C203 3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v3010/C203_3.0.10_Modbus_fi.pdf), entries 585, 751 |

None of these writes have been tested on hardware yet. The A203 document is titled A203XL, so check that map against your unit.

## Local checks

Run these commands from the repository root in a Python virtual environment. Tests use fixtures and a local simulator.

```sh
python3 -m pip install pyserial==3.5
python3 -m unittest discover -s tests
python3 -m unittest discover -s docs/ouman/bench
```

Keep controller exports, credentials and logs outside the repository. See [LICENSE](LICENSE).
