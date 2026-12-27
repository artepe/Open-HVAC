# Ouman S203 · Mini USB service console and Modbus map

Status: **tested on a physical S203 controller** on 15 Dec 2026. The controller was in live use (outdoor sensor, heating circuit L1 and domestic hot water active), connected to a Mac (macOS 27.2, Apple silicon) by its Mini USB port. The tool here is a command-line tool. [Service Pro Studio](https://github.com/artepe/Open-HVAC/tree/main/tools/service_pro) reads the same points and changes display names over USB.

## Hardware verification summary

| Test on the physical controller | Result |
| --- | --- |
| USB enumeration and identity check (`S203 16M`, 3.0.10) | passed |
| Full read of all 640 mapped points (values, settings, manual modes, alarms, time-program states) | 640/640, no errors |
| Guarded writes on an unused circuit (real, enumeration, out-of-range, struct syntax) | behaved as documented below. Every value was restored and verified by readback |
| Full before/after comparison of 314 settings and alarms | 0 differences |
| Flash directory listing (`DIR A:`) | 90 files listed |
| Modbus RTU on this unit | not tested (no RS-485 bridge connected) |

Over USB you can read every value needed for monitoring: temperatures, setpoints, calculated targets, actuator and relay outputs, inputs, alarms, manual modes and time-program states. The exceptions are the controller clock and the time-program switching times, which are available only over Modbus.

## Device

| Item | Observation |
| --- | --- |
| Controller | S203 16M, application 3.0.10 (`GETVALUE 1 28`, `1 12`), Ouflex C platform 5.1.30 (`1 630`, `1 629`), build 1 Dec 2022, HW 3.6 (`READHWVER`) |
| USB | VID `0x2764`, PID `0x1770`, product "OUMAN USB Device", CDC ACM. macOS creates `/dev/cu.usbmodem…` without an extra driver |
| Serial | 115200 8N1, DTR on, RTS off. Commands end with CR. Answers are single CRLF lines |
| Commands | Same console as the C203 (see `../c203/USB.md`). `LISTOFCOMMANDS` arrives scrambled over USB on this unit, so its help text is unreliable |

## Reads

`GETVALUESTRUCT <obj> <prop>` → `<obj> <prop>:<type>#<flag>#<value>#`. Note the trailing `#`. Types seen: 8 real (three decimals), 29 integer or enumeration, 4, and 10 string `{size#len#text}`. The flag was 0 in every answer.

- All 640 points in `s203.json` read without errors. 539 points took about 48 s.
  - 500 points use property 85 (values and settings), 90 use 661 (manual mode) and 50 use 662 (alarm state).
- Clock and time-program switching times have no object reference. They are available only over Modbus.

## Writes (verified, all restored)

Tested only on points of a disabled heating circuit (L2, `274/85 = 0`).

| Command | Answer | Readback |
| --- | --- | --- |
| `SETVALUE 459 85 3.5` (real, range 0.5–5) | `OK` | 3.500 |
| `SETVALUE 459 85 9.0` | `ERROR` | unchanged. The controller enforces min/max itself |
| `SETVALUESTRUCT 459 85 3.0` | `ERROR` | unchanged |
| `SETVALUESTRUCT 459 85 8#0#3.000#` | `OK` | 3.000. It needs the full `type#flag#value#` |
| `SETVALUE 501 85 1` (enumeration) | `OK` | 1 |

A full comparison before and after the tests showed 0 changes in 314 settings and alarms.

Not verified:
- whether written values survive a power cut
- writes to measurement or calculated points
- access levels.

## Flash (read-only listing)

`DIR` needs a drive argument. `DIR A:` lists the internal flash: 90 files, about 4.8 MB, including:
- `config.cfg` and `object_values.bin`
- `mbs_tcp.mbs`
- texts, menus, event and alarm logs, trend logs
- I/O and HMI firmware images.

Other drive letters list nothing. The tool never sends `DIR`, `UPLOAD` or any file command.

## Modbus RTU

From Ouman's Modbus guide (YM0105) and the S203 3.0.10 export:
- RS-485 terminals A+ (3), B− (6), BG (5), galvanically isolated, master or slave.
- Address and speed are set on the controller (network settings → RTU settings). Supported speeds are 4800, 9600, 19200 and 38400.
- Holding registers 201–1367, document address = PDU + 1. 340 are S16, 215 U16, 12 U32 and 1 S32. Temperatures are S16 with scaling 10.
  - The older 2.x templates used S32 pairs. Do not mix them up.
- Every one of the 618 Modbus points maps to an object/property in `s203.json`, so a USB snapshot gives the expected value for each register.

The Modbus side was not tested live on this unit (no RS-485 bridge was connected).

## Usage

Run the commands in `tools/service_pro/s203`. Both setting commands validate the selected point and its limits against the S203 16M 3.0.10 map. The test command returns success only after the controller accepts the change, the new value is read back, and restoration is accepted and verified. A zero hold time still checks the value. If another value appears during the test, the tool stops without overwriting it. Inspect the panel after any unconfirmed restoration.

```sh
python s203_map.py VENDOR_DIR s203.json        # VENDOR_DIR: the two files listed in s203.json "sources"
python s203_usb.py snapshot s203.json out.json --log usb.jsonl
python s203_usb.py set 459 85 3.5 --expect 4.0 --log usb.jsonl     # change a setting and keep it
python s203_usb.py write 459 85 3.5 --expect 4.0 --log usb.jsonl   # write test: readback, restore, verify
```

`set` accepts settings (point type 13, inside the map's min and max) and selections (point type 12, one of the enumerated values). It stops if the current value differs from `--expect`, sends the change once and lets the readback decide the result, also when the controller's reply was lost. The exit code is 0 when the new value was read back and 2 otherwise. With `--log`, every command is in the log before it is sent. Take a snapshot before changing many settings, so you can compare or restore them.
