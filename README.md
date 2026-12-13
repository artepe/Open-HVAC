# Open-HVAC · Ouman

Local monitoring and service tools for the EH-800B, Ouflex, EH-201 and 203 families. This independent project is unaffiliated with Ouman Oy.

| Controller | Interface | What you can use |
| --- | --- | --- |
| [EH-800B](#eh-800b) | USB CDC ACM | Home Assistant YAML integration, v0.1.2 |
| [Ouflex](#ouflex) | Modbus TCP and native RPC | Experimental Home Assistant integration and separate Python RPC client |
| [EH-201/V and EH-201/L](#eh-201v) | MODBUS-200 | Selected setpoint writes and separate native RS-232 reads for EH-201/V |
| [EH-203, A203, S203, C203](#203-family) | Modbus | Python register definitions and selected setpoint writes |

The operator reports testing almost all features on the EH-800B and Ouflex bench units. See the [test report and export tools](docs/ouman/bench/README.md) for recorded results and limitations. These observations apply to specific devices and software versions.

## EH-800B

Copy [ouman_eh800](custom_components/ouman_eh800) into Home Assistant's `/config/custom_components/`. Follow the [USB setup guide](docs/STABLE_RELEASE_v0.1.2.md). Start with the sensor block in [configuration.example.yaml](configuration.example.yaml) and set the serial path for your host.

The integration polls 28 indexed channels and rejects incomplete frames. Some channel meanings remain unknown. The optional number platform requires `allow_writes: true`, starts with unknown values instead of placeholders, and exposes real controls without automatic rollback. Write acknowledgements are checked, but are not independent device readback. IDs now include a hash of the configured serial path; existing Home Assistant registries and dashboards may need migration. Read the [PID and valve warning](docs/PID_KNOWN_ISSUES.md) before enabling it.

## Ouflex

1. Copy [ouman_ouflex](custom_components/ouman_ouflex) into `/config/custom_components/` and restart Home Assistant.
2. Open Settings → Devices & services → Add integration. Search for Ouflex and enter the controller address, Modbus TCP port and unit ID.
3. Import the application map from a trusted local network or disable automatic FTP import and supply a normalized JSON map. Check units and values against the panel before changing a setting.

The Home Assistant integration is read-only by default; enable writes explicitly in integration options. Replacing the point map resets write access and policy. A normalized JSON point needs RW holding access, a source, numeric bounds and a number, switch or select entity. Explicit write restrictions remain in effect. A nonempty policy requires a matching map digest, identity and individual verification. Use the integration options to disable writes. FTP and Ounet XML imports remain read-only. Alarm acknowledgements and manual-mode registers are excluded.

One Modbus run reported 240 of 240 point reads and 24 of 24 calendar block reads. A separate EK1 bench session used native RPC. The Home Assistant integration requires Modbus TCP. The [RPC client](tools/outool/README.md) supports property reads and **explicitly enabled scalar writes**. For local exports use the [offline connection analyzer](docs/ouman/ouflex/offline/README.md).

## EH-201/V

The [native library](ouman_native) uses 4800 baud, 8N1. A firmware 1.28 bench run returned data for 58 of 256 IDs and rejected 198. The [sanitized frames](tests/fixtures/ouman_eh201v/frames.json) cover identity, status and selected measurements. Native serial writes remain unverified. Use the MODBUS-200 path below for supported EH-201/V and EH-201/L settings. There is no Home Assistant component for this model here.

## 203 family

[ouman_203.py](ouman_203.py) contains register metadata. Supply your own Modbus client. EH-203 requires a MODBUS-200 interface or equivalent gateway. Its native serial port alone does not provide Modbus. The EH-203 subset covers firmware 1.22 and later 1.x versions and 2.x. A203, S203 and C203 each have separate tables for the versions in `VERSIONS`. Physical verification is pending.

```python
from ouman_203 import eh203_profile

for point in eh203_profile("2.18c"):
    print(point.key, point.address - 1, point.decimals)
```

The example prints zero-based wire addresses. All profiles store one-based addresses. Subtract one only when your client expects zero-based offsets.

## Modbus setpoint writes

The [Python API](ouman_203.py) exposes these experimental controls. It never writes during discovery. No physical writes were performed to validate this release.

| Model | Keys accepted by write_setting | Register reference |
| --- | --- | --- |
| EH-201/V | dhw_target | [MODBUS-200](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf), address 172 |
| EH-201/L | l1_room_target | MODBUS-200, address 143 |
| EH-203 | l1_room_target, l2_room_target, dhw_target | MODBUS-200, addresses 143, 148 and 172 |
| A203 | l1_room_target, l2_room_target | [2.0.2](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/A203/v202/A203_2.0.2_Modbus_fi-FI.pdf), table entries 818 and 905 |
| S203 | l1_room_target, l2_room_target | [3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/S203/v3010/S203%2016MBModbus_FI.pdf), table entries 793 and 713 |
| C203 | l1_room_target, l2_room_target | [3.0.10](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v3010/C203_3.0.10_Modbus_fi.pdf), table entries 585 and 751 |

Confirm the actual model, firmware, client address convention and panel reading before use. The A203 PDF carries an A203XL heading. Confirm the application map independently. Legacy offsets are zero-based. The modern profiles assume one-based tables. Every setting here assumes tenths of a degree. Check the register against the current panel value on your hardware. The documented protocol limits are not recommended operating temperatures.

```python
from custom_components.ouman_ouflex.modbus import Client
from ouman_203 import settings, write_setting

def change_setting(host, unit, model, firmware, key, current_panel_value, requested_value):
    client = Client(host, unit=unit)
    return write_setting(client, model, firmware, key, requested_value,
                         expected=current_panel_value)
```

Use a Modbus TCP endpoint or an RTU gateway. List controls with `settings(model, firmware)`. The client checks the previous value, skips unchanged settings and reads back after one write. These checks are separate transactions. A concurrent change can occur between them. On timeout or mismatch inspect the panel before retrying. There is no automatic rollback.

## Verification and release policy

Distinguish a protocol investigation, a simulator test, a single-controller bench test, and a production field test. Keep controller model, firmware, tested operations and observed outcomes with the evidence. A valid acknowledgement is not proof of persistent configuration or physical safety. Do not retry an uncertain write automatically. Automatic restoration exists for the isolated Ouflex write-test transaction only; ordinary writes require an operator recovery plan. Do not expose unauthenticated controller services to the internet. This hardening change requires simulator, Home Assistant and isolated bench verification before release.

## Local checks

Run these commands from the repository root in a Python virtual environment. Tests use fixtures and a local simulator.

```sh
python3 -m pip install pyserial==3.5
python3 -m unittest discover -s tests
python3 -m unittest discover -s docs/ouman/bench
```

Keep controller exports, credentials and logs outside the repository. See [LICENSE](LICENSE).
