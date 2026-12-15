# Open-HVAC

Local tools for reading, monitoring and servicing Ouman controllers and NIBE heat pumps. The idea is to keep existing heating controls in service and connect them to Home Assistant or other local software, without replacing the controller.

Independent project, not affiliated with Ouman Oy or NIBE.

| Controller | Interface | What you can use |
| --- | --- | --- |
| [EH-800B](#eh-800b) | USB CDC ACM | Home Assistant YAML integration, v0.1.2 |
| [Ouflex](#ouflex) | Modbus TCP and native RPC | Stable Home Assistant integration and separate Python RPC client |
| [C203 1.5.4](tools/service_pro/c203/README.md) | Modbus RTU over USB or ESP32-S3; COM5 Mini USB service interface | Read-only Service Pro view, register export and CLI; [COM5 USB reader](tools/service_pro/c203/USB.md) (interim) |
| [NIBE F1345](tools/service_pro/nibe/README.md) | USB service console (EMMY COM) on macOS | Service Pro view: overview, compressors, settings with confirmed writes, snapshots and register discovery |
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

The [C203 1.5.4 RTU reader](tools/service_pro/c203/README.md) uses the manufacturer’s version-specific XML files and supports an optional macOS Service Pro add-on. Its temperature measurements use signed 32-bit values in two words. The existing C203 3.0.10 tables use different offsets and widths. Check the application version before choosing a profile.

[ouman_203.py](ouman_203.py) contains register metadata. Supply your own Modbus client. EH-203 requires a MODBUS-200 interface or equivalent gateway. Its native serial port alone does not provide Modbus. The EH-203 subset covers firmware 1.22 and later 1.x versions and 2.x. A203, S203 and C203 each have separate tables for the versions in `VERSIONS`. Physical verification of these register subsets is pending.

```python
from ouman_203 import eh203_profile

for point in eh203_profile("2.18c"):
    print(point.key, point.address - 1, point.decimals)
```

The example prints zero-based wire addresses. All profiles store one-based addresses. Subtract one only when your client expects zero-based offsets.

## Modbus setpoint writes

The [Python API](ouman_203.py) supports the settings below. Discovery does not write anything. These particular controls still need hardware write tests.

| Model | Keys accepted by write_setting | Register reference |
| --- | --- | --- |
| EH-201/V | dhw_target | [MODBUS-200](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf), address 172 |
| EH-201/L | l1_room_target | MODBUS-200, address 143 |
| EH-203 | l1_room_target, l2_room_target, dhw_target | MODBUS-200, addresses 143, 148 and 172 |
| A203 | l1_room_target, l2_room_target | [2.0.2](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/A203/v202/A203_2.0.2_Modbus_fi-FI.pdf), table entries 818 and 905 |
| S203 | l1_room_target, l2_room_target | [3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/S203%2016MBModbus_FI.pdf), table entries 793 and 713 |
| C203 | l1_room_target, l2_room_target | [3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v3010/C203_3.0.10_Modbus_fi.pdf), table entries 585 and 751 |

Check the model, firmware, addressing and value against the controller panel before writing. Legacy offsets are zero-based; modern profiles use one-based tables. These settings use tenths of a degree. The A203 reference PDF is headed A203XL, so verify its map separately. Protocol limits are not safe operating limits.

```python
from custom_components.ouman_ouflex.modbus import Client
from ouman_203 import settings, write_setting

def change_setting(host, unit, model, firmware, key, current_panel_value, requested_value):
    client = Client(host, unit=unit)
    return write_setting(client, model, firmware, key, requested_value,
                         expected=current_panel_value)
```

Use a Modbus TCP endpoint or RTU gateway. List available controls with `settings(model, firmware)`. Writes check the old value, skip unchanged values and read back the result. The check and write are separate transactions, so another client can change the setting in between. If a write times out or readback differs, check the panel before retrying. There is no automatic rollback.

## Local checks

Run these commands from the repository root in a Python virtual environment. Tests use fixtures and a local simulator.

```sh
python3 -m pip install pyserial==3.5
python3 -m unittest discover -s tests
python3 -m unittest discover -s docs/ouman/bench
```

Keep controller exports, credentials and logs outside the repository. See [LICENSE](LICENSE).
