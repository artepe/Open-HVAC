# Ouman EH-20x and 203 family Modbus setpoints · 1.0.1

Register tables and checked setpoint writes for Ouman EH-201/V, EH-201/L, EH-203 (through MODBUS-200), A203, S203 and C203.

## What's included
- `ouman_203.py`: register tables per model and firmware, `settings(model, firmware)` and `write_setting(...)`.
- `custom_components/ouman_ouflex/modbus.py` provides Modbus TCP reads, writes and identification. EH setpoint changes require `identify()` and a gateway that passes [FC43 identification](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=24). The client checks the vendor, controller type and program version.

**Alarm warning.** The MODBUS-200 card acknowledges alarms when updating registers 254 and 255, which can silence the local buzzer. Verify alarm delivery independently. See [Ouman's manual, page 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7).

| Model | Settings |
| --- | --- |
| EH-201/V | `dhw_target` |
| EH-201/L | `l1_room_target` |
| EH-203 | `l1_room_target`, `l2_room_target`, `dhw_target` |
| A203 (2.0.2), S203 and C203 (3.0.10) | `l1_room_target`, `l2_room_target` |

```python
from custom_components.ouman_ouflex.modbus import Client
from ouman_203 import write_setting

client = Client("192.168.1.50", unit=1)
write_setting(client, "EH-203", "2.18c", "l1_room_target", 21.5, expected=21.0)
```

`expected` is the value shown on the panel. The write stops if the controller reports something else, skips unchanged values and reads the result back. EH-20x controllers need a MODBUS-200 interface or an equivalent gateway.
