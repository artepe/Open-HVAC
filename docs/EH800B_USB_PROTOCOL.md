# EH-800B service USB port

Reference for the text shell on the EH-800B service Mini-USB port. Everything here was observed on one EH-800B with firmware V3.1.3 (FreeRTOS V5.2.0) in December 2026. Other firmware versions may behave differently.

## Connecting

- USB CDC ACM, vendor:product `EB03:0920`. Linux shows it as `/dev/ttyACM*`, with a stable name under `/dev/serial/by-id/`. macOS shows it as `/dev/cu.usbmodem*`.
- End each command with CR LF; LF alone also works. Replies end with CR LF. There is no prompt after a command that worked. `B:\>` only appears after `Unknown command`.
- The controller reads the port about every 500 ms, so a reply comes about half a second after the command. **Wait for the reply before you send the next command.** A command that arrives while the previous one is still being handled is dropped.
- Don't send empty lines to wake the shell. Each one gets an `Unknown command` reply that then mixes with the next answer.
- Some replies are late. `GET PROPERTY 84` answered after about nine seconds every time. Check the property number in each reply instead of assuming it belongs to your last command.
- Use one program at a time. Two programs sending commands at once lose each other's replies.

## Commands

`?` lists `FORMAT`, `DELETE`, `DOWNLOAD`, `UPLOAD`, `KEYECHO`, `LIST`, `MEASUREMENTS`, `OSINFO`, `DEVINFO`, `RENAME`, `TYPE`, `TIME`, `SET CLOCK`, `SET DATE`, `SET DAY`, `FIRMWARE` and `PTESTER`. Sending `GET` or `SET` on its own prints more usage text, including commands that `?` leaves out.

| Command | Reply | Notes |
| --- | --- | --- |
| `MEASUREMENTS` | 28 lines, one value each with the unit `C`, `%` or `dig` | Lines 15, 16, 25 and 26 are percentages, line 28 is digital, the rest are °C. The sensor names are in `eh800_names.py`. |
| `DEVINFO` | Model and firmware, serial number, MAC address, actuator type | `MAC Address: 0` on a unit without Ethernet. |
| `OSINFO` | RTOS version and number of tasks | |
| `TIME` | `Monday, 2026-12-14 21:8.14` | Minutes and seconds aren't zero-padded. |
| `GET TIME` | `TIME: 0 14.12.2026 21:08:14` | The first number is the weekday, 0 = Monday. Easier to parse than `TIME`. |
| `SET CLOCK hh mm ss` | `OK` | |
| `SET DATE yyyy mm dd` | `OK` | |
| `SET DAY d` | `OK` | 0 = Monday. |
| `GET IPCONFIG` | `IP:`, `NETMASK:`, `GATEWAY:` and `PORT:` lines | The usage text spells it `IPCNFIG`, which doesn't work. |
| `SET IP a.b.c.d` | nothing | `SET NETMASK`, `SET GATEWAY` and `SET PORT n` work the same way. The values land in properties 389–400 and 405. |
| `GET PROPERTY n` | `PROPERTY(n):'NAME'(min-max) = value` | Text properties reply `PROPERTY(n):'NAME' = text`. |
| `SET PROPERTY n value` | Same format, showing the value that was stored | See [Properties](#properties). |
| `LIST` | Date, name and size of each file, then the space used | |
| `TYPE name` | The file as text | Shows the XModem padding at the end of files written over USB. |
| `UPLOAD name` | XModem, controller to PC | See [XModem](#xmodem). |
| `DOWNLOAD name` | XModem, PC to controller | Prints `128 Bytes Received.` |
| `RENAME old new` | `OK` | |
| `DELETE name` | `OK` | `File not found or open.` if the file doesn't exist. |
| `KEYECHO` | | Restarts the controller. See [KEYECHO](#keyecho). |
| `FORMAT`, `FIRMWARE`, `PTESTER` | | Not tested. `FORMAT` erases the file system. |

## Properties

302 property numbers answer `GET PROPERTY`. `objects.ini` lists 276 of them in 277 sections (388 appears twice). The other 26 aren't in `objects.ini`:

- 4 `HALYTYSLOKIN_TYHJENNYS`: writing 1 empties the alarm log.
- Text: measurement names 9, 10, 354, 355, 358, 359 and 360, alarm names 28 and 383, 51 `SETTINGS_NIMI`, the L1 and L2 circuit names 131 and 218, 405 `PORTTI` (the web port as text), 420 `VAYLA_MITT1_NIMI`, and 401 `WEB_TUNNUS` and 402 `WEB_SALASANA`.
- State: 132 and 219 `L1/L2_TILAN_ASETTAJA`, 133 and 220 `L1/L2_OHJAUS`, 335 `RELE_TILA`, 361 `RELEEN_KELLON_TILA`, and 369–371, whose names are unreadable.

**The web user name and password (401 and 402) can be read by anyone with USB access.** Change them from the defaults if the unit is on a network.

How the controller handles values:

- Values are unsigned 16-bit. Negative numbers come back as 65536 + value, so −45 reads as 65491. `SET PROPERTY` accepts either form.
- `SET PROPERTY` clamps the value to the range without an error, and the reply shows what was stored. Writing 101 to a 0–100 setting stores 100. Text sent to a numeric setting is clamped too.
- Ranges shown as `0-0`, and ranges with a negative minimum, aren't checked. Any value is stored, so check these yourself.
- If a setting already holds a value outside its range, any `SET` clamps it, and you can't write the old value back.
- The range the controller reports can differ from `objects.ini`. Property 81 reports 0–950 but `objects.ini` says 100–500.
- Every `SET PROPERTY` saves `objects.dat` to flash straight away. Don't write settings in a fast loop.
- Text properties keep only the first word of what you send. The controller stores the text in `suomi.edt`.
- Writing the control mode (59), the manual valve position (92) or the valve direction (94) makes the controller re-initialise the valve, even if you set the value straight back. See [PID_KNOWN_ISSUES.md](PID_KNOWN_ISSUES.md).

## Files

`LIST` showed 33 files using about 140 kB of 1 MB:

| File | Contents |
| --- | --- |
| `objects.dat` | All settings, binary. Rewritten on every `SET PROPERTY`. |
| `objects.ini` | Created when read with `TYPE` or `UPLOAD`: one section per property with its name, value and range, Latin-1. Listed with size 0. |
| `english.lng`, `svenska.lng`, `eesti.lng`, `polish.lng`, `russian.lng` | Display texts: UTF-8 with BOM, `id|text` lines ending in CR LF. The Finnish texts are built into the firmware. |
| `suomi.edt` | Changed Finnish texts, such as circuit and measurement names, in the same `id|text` format. |
| `smallfont.ehf` | Font: an `EHFT` header and a glyph table. |
| `*.bmp` | Display images in the B2 format below. |
| `L1_week.tpg` | L1 weekly program: lines `day,hour,minute:level` (day 0 = Monday) ending in LF CR, padded with zero bytes to 400 bytes. |
| `L1_cndr.tpg` | L1 special calendar, 400 bytes. An empty one is `FF` followed by zeros. |
| `trend.log` | Trend history, see below. |
| `trend.otr` | Listed as 1 byte, but `UPLOAD` returns about ten days of trend data as CSV. |
| `alarm.log` | Alarm history, binary. |
| `error.log` | One line per restart: `YYYYMMDDhhmm 001`. |

`trend.log` starts with 16-bit words: the next record index, the capacity (1440), the record size (22) and nine channel numbers. Then come 1440 records, each a 32-bit local-time timestamp and nine signed 16-bit values in tenths, where −9999 means no sensor. That makes 24 + 1440 × 22 = 31704 bytes.

## Display images

The `.bmp` files are not Windows bitmaps:

- They have the same 54-byte header, but the first two bytes are `B2` instead of `BM`, and there is no palette.
- Each pixel takes 2 bits, giving four grey levels: 0 is white and 3 is black. The first pixel of each byte is in the lowest two bits.
- Rows are padded to whole bytes, not to 4 bytes, and the top row comes first even though the height is positive.

`start.bmp` is the 240 × 64 start-up screen. The menu backgrounds are `L1_bg`, `alarm_bg` and `sch_bg` (80 × 48), `curve_bg` (65 × 54), `ea_bg` (62 × 48), `rele_bg` (92 × 58) and `set_bg` (100 × 48). The 16 × 16 icons are `alertsb`, `curve`, `curve2`, `ea`, `ea2`, `l1b`, `l2b`, `rele`, `schedule` and `settings`.

Reading the images with `UPLOAD` works. Writing images back hasn't been tested yet.

## XModem

- `UPLOAD`: after the command, wait about 0.75 seconds and send `C` to ask for CRC mode. Repeat `C` every second until the first 128-byte block arrives.
- `DOWNLOAD`: send 128-byte blocks with CRC. The controller keeps the padding of the last block (0x1A bytes), so the stored file grows to the next multiple of 128 bytes. A file whose size isn't a multiple of 128 can't be written back byte for byte. The file system allocates space in 256-byte units.
- The firmware keeps some files in memory. Replacing `suomi.edt` over XModem left the old text pointers in place: texts missing from the new file showed garbage until the next restart. Change texts with `SET PROPERTY` instead.

## KEYECHO

`KEYECHO ?` printed the start of a usage line (`Key pressed: …`) and then the controller restarted. The USB device disappeared and `error.log` gained a restart line. It also created `Service.ini` containing `[Service]` and `keylog=0`. Don't use `KEYECHO` on a running system.
