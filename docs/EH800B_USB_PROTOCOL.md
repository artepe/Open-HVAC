# EH-800B service USB port

Reference for the text shell on the EH-800B service Mini-USB port. Everything here was observed on one EH-800B with firmware V3.1.3 (FreeRTOS V5.2.0) in December 2026. Other firmware versions may behave differently.

See [the V3.1.3 bench report](ouman/eh800b/README.md) for tested property IDs, display checks, model identification and firmware availability.

## Connecting

- USB CDC ACM, vendor:product `EB03:0920`. Linux shows it as `/dev/ttyACM*`, with a stable name under `/dev/serial/by-id/`. macOS shows it as `/dev/cu.usbmodem*`.
- End each command with CR LF; LF alone also works. Replies end with CR LF. There is no prompt after a command that worked. `B:\>` only appears after `Unknown command`.
- The controller reads the port about every 500 ms, so a reply comes about half a second after the command. **Wait for the reply before you send the next command.** A command that arrives while the previous one is still being handled is dropped.
- Don't send empty lines to wake the shell. Each one gets an `Unknown command` reply that then mixes with the next answer.
- Some replies are late. `GET PROPERTY 84` took about nine seconds in earlier tests. On 30 December two separate attempts produced no usable reply within 15 and 26 seconds. Check the property number in each reply instead of assuming it belongs to your last command.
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

Earlier bench tests recorded 302 property numbers for `GET PROPERTY`. Some direct replies, including property 84, were missing in later tests. `objects.ini` lists 276 of them in 277 sections (388 appears twice). The other 26 aren't in `objects.ini`:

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
| `objects.dat` | Binary property records. Rewritten on every `SET PROPERTY`. |
| `objects.ini` | Created when read with `TYPE` or `UPLOAD`: one section per property with its name, value and range, Latin-1. Listed with size 0. |
| `english.lng`, `svenska.lng`, `eesti.lng`, `polish.lng`, `russian.lng` | Display texts: UTF-8 with BOM, `id|text` lines ending in CR LF. The Finnish texts are built into the firmware. |
| `suomi.edt` | Changed Finnish texts, such as circuit and measurement names, in the same `id|text` format. |
| `smallfont.ehf` | Font: an `EHFT` header and a glyph table. |
| `*.bmp` | Display images in the B2 format below. |
| `L1_week.tpg` | L1 weekly program: lines `day,hour,minute:level` (day 0 = Monday) separated by LF CR. The final event has no separator. Zero-padded to 400 bytes. |
| `L1_cndr.tpg` | L1 special calendar, 400 bytes. An empty one is `FF` followed by zeros. |
| `trend.log` | Trend history, see below. |
| `trend.otr` | Listed as 1 byte, but `UPLOAD` returns about ten days of trend data as CSV. |
| `alarm.log` | Alarm history, binary. |
| `error.log` | One line per restart: `YYYYMMDDhhmm 001`. |

## Observed binary layouts

The [L1 project tool](../tools/eh800/README.md) checks an export locally. These
layouts were verified on one EH-800B 3.1.3. The settings file contains data.
There was no controller executable among the 33 file entries. The USB help
describes FIRMWARE as an update command. It does not document reading back
the installed program.

The offline `eh800-verify` command reconstructed the 33 file entries
from one complete USB export in memory. All 256671 bytes matched. This
includes virtual files, such as objects.ini, and omits wire padding.
It preserves opaque data as described in the tool README. The first
pair of trend transfers shared 1439 timestamps. A second pair shared
all 1440. No program image, flash map or recovery export was observed.

### Property store

The 3192-byte objects.dat begins with 03 00. The remaining records are in
objects.ini order. Offsets are relative to the beginning of each record.

| Offset | Numeric record | Text record |
| --- | --- | --- |
| 0 | Property ID, u16 LE | Property ID, u16 LE |
| 2 | Tag, u16 LE | 0x1022 |
| 4 | Value, u16 LE | 66 opaque bytes, omitted from reports |
| 6 | Lower bound, u16 LE | |
| 8 | Upper bound, u16 LE | |

There are 270 numeric records of 10 bytes and 7 text records of 70 bytes,
accounting for all 3192 bytes including the prefix. All 270 value and limit
triples matched the companion INI modulo 65536. The parser uses the INI
for signed interpretation. ID 388 occurs at offsets 1212 and 3182 with
tags 0x0006 and 0x1006. Bit 0x1000 also occurs in numeric tags.
The prefix and individual flag meanings remain unknown.

A controlled edit of property 67 through the normal single-property
interface confirmed the prediction. Raising the first L1 point by 1 °C
changed only byte 2536, the low byte of its 16-bit value. The export after
restoring the point was identical to the original in all 3192 bytes.
Offsets are file positions. No MCU memory addresses were inferred.

A second controlled test covered property 84. Neither the trial write
nor the restoration yielded a valid direct acknowledgment. Separate
exports of both objects.dat and objects.ini taken before, during and
after the trial showed the requested one-unit change and the return to
the initial value. Only byte 2676 changed in objects.dat. Both exports
matched their original contents byte for byte after restoration. A missing
reply does not mean a write failed. Verify the state before taking any
further action. The normal single-point writer does not support ID 84.

### Hourly updates

Two captures around an hour boundary differed at only three value bytes.
ID 29 (hour) and 31 (counter) advanced by one. ID 32 increased by the
outdoor temperature expressed in tenths of a degree. This is consistent
with an accumulator. The exact sample timing and daily rollover remain
unverified. Do not try to restore such counters from a previous snapshot.

### Trend records

The 24-byte header contains 12 little-endian 16-bit words. They give the
next record position, capacity (1440), record size (22), and nine channel
IDs. Each record holds a 32-bit local wall-clock timestamp in seconds
since 1970 followed by nine signed 16-bit words. Skip missing values
(-9999). On a full ring the next position is the oldest sample.

In 1440 matched rows of trend.log and trend.otr, channels 2 (outdoor),
3 (L1 supply) and 275 (calculated target) used tenths of °C. Channel
272 (L1 valve position) used **whole percent**. The other five channels
held only zeros or missing values. Their scales are unconfirmed. Compare
exports by timestamp because a transfer can span a sample boundary.

### Display font

The observed smallfont.ehf prefix is EHFT followed by 01 09 0B. The
little-endian count at byte 7 is 195. Starting at byte 9 each four-byte
index entry holds a 16-bit character code and 16-bit absolute offset.
The first glyph starts at 0x315. Each has width and height bytes followed
by two 16-bit fields, then one bit per pixel in row order, high bit first.
Rows share bytes. All 194 successive offsets agree with this sizing.
The last 85 bytes repeat the preceding 85 bytes exactly. Their role is unknown.

The first field is 1 for digits, 2 for uppercase letters and 4 for
lowercase letters. Other characters vary. The second field is 0x08 on
Cyrillic, 0x10 on Polish-specific letters, 0x20 on Õ, Ü, Š and Ž and
their lowercase forms. Its pattern suggests a language mask. The runtime
use of both fields is unverified.

Preserve repeated IDs and report irregular lines when reading language
tables. In this capture the Swedish table has two entries for 55, the
English entry starting with 353 lacks a vertical bar, and an Estonian
line has no ID. A strict decimal ID and separator occur for 562 distinct
IDs across the five tables, of which 559 are present in every language.

## Display images

The `.bmp` files are not Windows bitmaps:

- They have the same 54-byte header, but the first two bytes are `B2` instead of `BM`, and there is no palette.
- Each pixel takes 2 bits, giving four grey levels: 0 is white and 3 is black. The first pixel of each byte is in the lowest two bits.
- Rows are padded to whole bytes, not to 4 bytes, and the top row comes first even though the height is positive.

`start.bmp` is the 240 × 64 start-up screen. The menu backgrounds are `L1_bg`, `alarm_bg` and `sch_bg` (80 × 48), `curve_bg` (65 × 54), `ea_bg` (62 × 48), `rele_bg` (92 × 58) and `set_bg` (100 × 48). The 16 × 16 icons are `alertsb`, `curve`, `curve2`, `ea`, `ea2`, `l1b`, `l2b`, `rele`, `schedule` and `settings`.

On 30 December 2026 a temporary marker was verified on the seven named
menu backgrounds, the ten icons and the start image via USB. Each test staged a new B2 file
under a fresh name, retained the original **on the controller** and swapped
the file names. The image read from the normal menu file name matched the
test pixels. Restoring the original name preserved its exact length and bytes
in all 18 cases. The temporary file was removed after verification.

This was a bench test. It did not establish when the LCD refreshes cached
resources. The unit was not rebooted to view the start image. Names are
changed one at a time, so interruption can leave files under temporary
names. The normal Service Pro pixel writer does not perform that name swap.
Re-sending a local backup through XModem can change its stored length.

## XModem

- `UPLOAD`: after the command, wait about 0.75 seconds and send `C` to ask for CRC mode. Repeat `C` every second until the first 128-byte block arrives.
- `DOWNLOAD`: send 128-byte blocks with CRC. The controller keeps the padding of the last block (0x1A bytes), so the stored file grows to the next multiple of 128 bytes. A file whose size isn't a multiple of 128 can't be written back byte for byte. The file system allocates space in 256-byte units.
- The firmware keeps some files in memory. Replacing `suomi.edt` over XModem left the old text pointers in place: texts missing from the new file showed garbage until the next restart. Change texts with `SET PROPERTY` instead.

### Display name overrides

On 30 December changing one single-word, previously overridden L2 name
(property 218) and changing it back returned the original string. The
controller also expanded the already padded suomi.edt from 128 to 200
bytes, preserving the initial two text rows but recording padding as two
extra rows. A pre-existing measurement label returned only padding before
the trial. The actual original file was recovered from a full 128-byte
backup. All 12 readable display names matched. A successful property
readback alone cannot establish that the overrides file is unchanged.
Service Pro checks the stored length before a name edit or undo and
blocks the operation if stored transfer padding is present.

## KEYECHO

`KEYECHO ?` printed the start of a usage line (`Key pressed: …`) and then the controller restarted. The USB device disappeared and `error.log` gained a restart line. It also created `Service.ini` containing `[Service]` and `keylog=0`. Don't use `KEYECHO` on a running system.
