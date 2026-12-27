# Ouman C203 · COM5 Mini USB service interface

Status: reads verified on one C203; setting writes use the `SETVALUE` syntax verified on an S203 (same Ouflex C console). [Service Pro Studio](https://github.com/artepe/Open-HVAC/tree/main/tools/service_pro) reads the points and changes display names over this port. Settings are changed from Python.

## Physically verified (one C203, 15 Dec 2026)

Controller: C203 application 1.5.4 on Ouflex C platform 4.3.4, hardware 2.0, platform build date 8 Feb 2019. Host: macOS 27.2 on Apple silicon.

| Item | Observation |
| --- | --- |
| USB identity | VID `0x2764`, PID `0x1770`, manufacturer "Ouman Oy", product "Ouman 6000", bcdDevice 1.00, USB 1.1 full speed, EP0 8 bytes |
| USB serial string | `0001A0000000`. The same constant is in the vendor firmware image, so it does not identify a unit |
| USB class | Device class 2. Interface 0: CDC ACM (2/2/0), one interrupt IN endpoint. Interface 1: CDC data (10/0/0), bulk IN and OUT. Both interface strings are "OUMAN_CDC" |
| macOS driver | Built-in `AppleUSBACMControl` and `AppleUSBACMData`. `/dev/cu.usbmodem0001A00000001` appeared without any extra driver |
| Serial settings | 115200 8N1, DTR on, RTS off (as Ouflex BA Tool). Commands end with CR. Each answer is one CRLF line. Multi-line output ends with `OK` |
| Unsolicited output | None during 3 s of passive listening after opening the port |
| Latency | About 650 ms for the first command after opening, then about 50–165 ms per command |
| Identity | `GETVALUE 1 31` → `OuflexC`. Object 1: property 28 `C203`, 70 `Ouflex C`, 12 `1.5.4`, 630 `4.3.4`, 629 `4.3.4 4MB` (read with GETVALUE only). `FIRMWARE` and `READHWVER` return the platform build and `2.0` |
| Value format | `GETVALUESTRUCT <obj> <prop>` → `<obj> <prop>:<type>#<flags>#<payload>`. Seen: type 8 REAL with three decimals, type 29 integer or enumeration, type 10 string `{size#length#text}`. Flags were 0 in every answer. Unknown objects or properties answer `ERROR` |
| Full read | 749 of 749 mapped points plus 4 identity reads: 753 commands in 109 s (10:13:34–10:15:23 EET) with no `ERROR`, no timeout and no slow answer |
| Cross-check with the Modbus RTU read (COM2, about 70 minutes earlier) | 348 of 349 settings identical. The other one is a running-hours counter: 40808.871 h over COM5, 40808 h over Modbus. All 162 manual-mode flags that both paths could read were identical. All 48 alarms were inactive on both paths. 167 measurements matched and 22 had changed, as expected for live values |
| Extra coverage | Register 1404 (UI13 manual status) answers Modbus exception 0x13, but its native point, object 184 property 661, reads normally over COM5 |

The controller's own `LISTOFCOMMANDS` lists 47 commands with Finnish help text, including SET, file transfer, format, erase, boot and firmware update commands.

## How the reader works

`c203_usb.py` refuses every command except `GETVALUESTRUCT <obj> <prop>`, `FIRMWARE` and `READHWVER` before writing a byte. A session opened with `write=True` also accepts `SETVALUE <obj> <prop> <value>`; file, format, erase, boot, key and firmware commands are always refused. It checks VID:PID, opens the port exclusively, verifies the description `C203` and application `1.5.4` before reading map points, and paces commands at least 30 ms apart. It does not read the serial number, so snapshots carry no unit identifier.

`c203_map.py` now keeps `objectid`, `propertyid` and `pointtype` from the vendor's Ounet XML for each register. 749 of the 764 points have a native reference. Clock and schedule blocks are Modbus-only.

```sh
.venv/bin/python c203_map.py . c203.json
.venv/bin/python check_usb.py --map-dir . --output "$HOME/C203-local"          # quick read, about 110 points
.venv/bin/python check_usb.py --map-dir . --output "$HOME/C203-local" --all    # all 749 points, about 2 minutes
```

The quick read covers sensors, valve and relay outputs, pumps, alarms, both heating curves and the main setpoints.

### Change a setting

```python
from c203_usb import Session, set_point
with Session("/dev/cu.usbmodem0001A00000001", write=True) as s:
    set_point(s, point, 1.5, expected=0.0)   # point: a writable row from c203.json
```

`set_point` checks the map limits or enumeration, reads the current value and stops if it differs from `expected`, sends `SETVALUE` once and reads the value back. The readback decides the result, also when the reply was lost or unclear. The controller also enforces its own limits and answers `ERROR` to out-of-range values. The back end for a Service Pro view (`Service` in `c203_usb.py`) logs each write to `C203-USB/writes.jsonl` before it is sent, and again when the readback has settled it. No view uses it yet.

## Sources

- Ouflex M BA user manual (YM0014E v2.11): "USB device connector: online connection for the tool, COM5" (translated from Finnish).
- Ouflex BA Tool user manual (YM0009C): COM5 is Mini USB, fixed at 115200 (p. 36). Process monitoring and trend monitoring over the USB COM port use the "Ouman API" protocol and need the same application in the tool and the device (p. 55–56).
- Modbus guide (YM0105): C203, S203, H23, Ouflex M and Ouflex M BA run on the Ouflex C platform. RS-485 terminals 21–23 carry Modbus RTU.
- Ouflex BA Tool 2.130 (local analysis of `OuFlexDevice.dll`): `CDeviceConnection.ReadOu6000Property` sends `GETVALUESTRUCT {0} {1}\r`. Port discovery opens Windows serial-device COM ports at 115200 8N1 and sends `GETVALUE 1 31`.

No public Ouman document describes the COM5 command protocol.

## Assumptions

- Other C203 1.5.4 units on Ouflex C 4.3.x answer the same way. Other application versions need their own Ounet map, and the reader refuses them.
- The second field is assumed to be a status flag. It was 0 in all 753 answers, so its meaning is unknown.
- In the vendor's 4.2.0 firmware image, the handlers for `GETVALUESTRUCT`, `FIRMWARE` and `LISTOFCOMMANDS` only look up and print values, and `READHWVER` calls a reader into an 11-byte buffer. The unit runs 4.3.4 with the same help text, but its handlers were not disassembled.

## Open items

- Alarm property 662 was 0 for every alarm. Its value while an alarm is active or acknowledged is unverified.
- `GETVALUESTRUCT 1 629` was not captured. The reader treats a failure as an empty field.
- Setting changes from a Service Pro view, and a live read of a C203 through the finished app.
- Long-running polling behaviour and the effect on the controller's own Modbus slave were not measured.
