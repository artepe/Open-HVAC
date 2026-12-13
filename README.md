# Open-HVAC

Tools for reading and adjusting Ouman heating controllers locally, mainly from Home Assistant. The point is to keep an old controller in service instead of replacing it just to get it on the network.

Not affiliated with Ouman Oy.

| Controller | Connection | What's here |
| --- | --- | --- |
| [EH-800B](#eh-800b) | Service USB port | Home Assistant integration |
| [Ouflex](#ouflex) | Modbus TCP, native RPC | Home Assistant integration (experimental), Python RPC client |
| [EH-201/V, EH-201/L](#eh-201) | Native RS-232, MODBUS-200 | Python library |
| [EH-203, A203, S203, C203](#203-family) | Modbus | Python register tables and setpoint writes |

I've tested the EH-800B, Ouflex and EH-201/V on my own units. The 203 family is built from Ouman's Modbus documents and hasn't been tried on hardware. If you have one of these controllers, open an [issue](https://github.com/artepe/Open-HVAC/issues) with the model, firmware and how you connected it.

**Writing settings changes the real controller.** Note the current value from the panel first so you can put it back. Nothing here rolls back automatically.

## EH-800B

The EH-800B has a text command shell on its service Mini-USB port. The integration polls `MEASUREMENTS` for 28 measurement channels and reads and writes 15 L1 settings with `GET PROPERTY` / `SET PROPERTY`.

Copy [custom_components/ouman_eh800](custom_components/ouman_eh800) to `/config/custom_components/` and add the platforms from [configuration.example.yaml](configuration.example.yaml). Setup details are in [docs/EH800B_USB.md](docs/EH800B_USB.md).

Don't touch the PID settings (P band, I time, D time). Changing them on my unit coincided with the valve misbehaving. See [docs/PID_KNOWN_ISSUES.md](docs/PID_KNOWN_ISSUES.md).

## Ouflex

1. Copy [custom_components/ouman_ouflex](custom_components/ouman_ouflex) to `/config/custom_components/` and restart Home Assistant.
2. Add the Ouflex integration and enter the controller IP, Modbus TCP port and unit ID.
3. By default the point map is downloaded from the controller over FTP. Those points are read-only. To get writable controls, turn off the FTP import and paste a JSON map. A point becomes a control when it has `access: RW`, `minimum`, `maximum`, a `source` and an `entity` of `number`, `switch` or `select`.

Writes can be turned off in the integration options.

[tools/outool](tools/outool/README.md) is a separate Python client for the Ouflex native RPC interface. It reads and writes single properties by object and property number.

## EH-201

[ouman_native](ouman_native) reads the EH-201/V over its native serial protocol (4800 baud, 8N1). I tested it on firmware 1.28, and the [frames in tests/fixtures](tests/fixtures/ouman_eh201v/frames.json) are from that unit. It only reads. Setpoints are written through MODBUS-200 (see below).

## 203 family

[ouman_203.py](ouman_203.py) has register tables for the EH-203 (through a MODBUS-200 interface) and for A203, S203 and C203 at the firmware versions in `VERSIONS`. Bring your own Modbus client.

```python
from ouman_203 import eh203_profile

for point in eh203_profile("2.18c"):
    print(point.key, point.address - 1, point.decimals)
```

Addresses are stored one-based, as in Ouman's tables. Subtract one if your client uses zero-based offsets.

## Modbus setpoint writes

`write_setting` changes one setpoint. It checks that the controller currently holds the value you pass as `expected`, writes the new value and reads it back.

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

## Tests

```sh
python3 -m pip install pyserial==3.5
python3 -m unittest discover -s tests
python3 -m unittest discover -s docs/ouman/bench
```

The tests run against fixtures and a local Modbus simulator; no controller needed.

MIT license, see [LICENSE](LICENSE).
