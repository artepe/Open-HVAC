# Open-HVAC · Ouman

Local monitoring and service tools for the EH-800B, Ouflex, EH-201 and 203 families. This independent project is unaffiliated with Ouman Oy.

| Controller | Interface | What you can use |
| --- | --- | --- |
| [EH-800B](#eh-800b) | USB CDC ACM | Home Assistant YAML integration, v0.1.2 |
| [Ouflex](#ouflex) | Modbus TCP and native RPC | Experimental Home Assistant integration and separate Python RPC client |
| [EH-201/V](#eh-201v) | Native RS-232 | Read-only Python library with recorded frame tests |
| [EH-203, A203, S203, C203](#203-family) | Modbus | Read-only Python register definitions |

The operator reports testing almost all features on the EH-800B and Ouflex bench units. See the [test report and export tools](docs/ouman/bench/README.md) for recorded results and limitations. These observations apply to specific devices and software versions.

## EH-800B

Copy [ouman_eh800](custom_components/ouman_eh800) into Home Assistant's `/config/custom_components/`. Follow the [USB setup guide](docs/STABLE_RELEASE_v0.1.2.md). Start with the sensor block in [configuration.example.yaml](configuration.example.yaml) and set the serial path for your host.

The integration polls 28 indexed channels. Some channel meanings remain unknown. The optional number platform exposes real controls without automatic rollback. Read the [PID and valve warning](docs/PID_KNOWN_ISSUES.md) before enabling it.

## Ouflex

1. Copy [ouman_ouflex](custom_components/ouman_ouflex) into `/config/custom_components/` and restart Home Assistant.
2. Open Settings → Devices & services → Add integration. Search for Ouflex and enter the controller address, Modbus TCP port and unit ID.
3. Import the application map from a trusted local network or disable automatic FTP import and supply a normalized JSON map. Keep points read-only while checking units and values against the panel.

One Modbus run reported 240 of 240 point reads and 24 of 24 calendar block reads. A separate EK1 bench session used native RPC. The Home Assistant integration requires Modbus TCP. The [RPC client](tools/outool/README.md) supports property reads and **scalar writes enabled by default**. For local exports use the [offline connection analyzer](docs/ouman/ouflex/offline/README.md).

## EH-201/V

The [native library](ouman_native) uses 4800 baud, 8N1. A firmware 1.28 bench run returned data for 58 of 256 IDs and rejected 198. The [sanitized frames](tests/fixtures/ouman_eh201v/frames.json) cover identity, status and selected measurements. EH-201/L remains unverified and the library rejects its identity. There is no Home Assistant component for this model here.

## 203 family

[ouman_203.py](ouman_203.py) contains register metadata. Supply your own Modbus client. EH-203 requires a MODBUS-200 interface or equivalent gateway. Its native serial port alone does not provide Modbus. The EH-203 subset covers firmware 1.22 and later 1.x versions and 2.x. A203, S203 and C203 each have separate tables for the versions in `VERSIONS`. Physical verification is pending.

```python
from ouman_203 import eh203_profile

for point in eh203_profile("2.18c"):
    print(point.key, point.address - 1, point.decimals)
```

The example prints zero-based wire addresses. All profiles store one-based addresses. Subtract one only when your client expects zero-based offsets.

## Local checks

Run these commands from the repository root in a Python virtual environment. Tests use fixtures and a local simulator.

```sh
python3 -m pip install pyserial==3.5
python3 -m unittest discover -s tests
python3 -m unittest discover -s docs/ouman/bench
```

Keep controller exports, credentials and logs outside the repository. See [LICENSE](LICENSE).
