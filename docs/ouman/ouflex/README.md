# Ouflex EK1 bench notes

For **Ouflex A**, use the [dedicated monitoring profile](ouflex-a.md).
The EK1 application, RPC tools and loader below target the original Ouflex.

The [application compiler](compiler/README.md) generated a new internal sum on the same
bench after the EK1 tests. See [measurements and restart limitations](compiler/BENCH.md)
before attempting a transfer.

These observations are from one EK1 1.1.2 application on device 2.3.3 and
platform 1.8.6. Check the installed map before applying them to another site.
The [interim research status](research/STATUS-2026-12-14.md) lists what is
verified on hardware, in a simulator, partly known or still open. The
[2026-12-22 update](research/STATUS-2026-12-22.md) adds Modbus write tests made with the
factory application, which the unit ran from that day until 2026-12-28. The
[27 December bench results](research/LIVE-2026-12-27.md) cover the
base I/O alarm, direct RPC schedule writes, persistence across restart
and a failed calendar clear that returned a success status. The
[2026-12-28 update](research/STATUS-2026-12-28.md) describes how EK1 was sent back to the unit
without the manufacturer's Ouflex Tool, then with our own settings and one changed wire, and it
controlled three circuits with simulated sensors. It also warns what EK1 does when a DHW sensor is
missing. The [29 December follow-up](research/LIVE-2026-12-29.md) covers
all ten alarm groups and the RPC alarm menus while the unit ran InternalSum.

Later the same day the controller ran [OmaLampo](research/OMALAMPO-2026-12-29.md),
[two small programs together](research/OMAERO-2026-12-29.md) and
[Oma EK1 TESTI](research/OMA-EK1-2026-12-29.md). The last test used simulated inputs
and internal valve commands. It took two starts. The [full three-circuit design](compiler/APPLICATION.md)
was tested in simulation only.

The [31 December flash map and boot checks](research/FLASH-2026-12-31.md)
explain which files matched the controller, where the kernel is likely stored
and why the observed clock jump alone cannot diagnose a failed update.

The [display notes](display/README.md) cover the integrated display firmware and
start image. The [console notes](console/README.md) cover the Linux console, the serial
ports and the open question of the mini-USB connector. The [project notes](project/README.md) describe the Ouflex Tool project stored on
the controller and an offline reader for it. The [offline connection analyzer](offline/README.md) explains how to follow a
signal across blocks. The experimental [application loader](loader/README.md) sends a
finished application to a test controller. The [Python helpers](../../../tools/outool/ek1.py) work
on data already obtained locally. They perform no network or device writes.

The [Nelipiiri 3+1 bench test](research/NELIPIIRI-2026-12-29.md) covers three heating
loops and domestic hot water on real sensor inputs, with the physical outputs isolated.
It explains why a successful start can still hide an error on the second Modbus master.

## Reading saved data

Run from the repository root with Python 3. Keep site files and message text
outside the repository.

```python
from pathlib import Path
from tools.outool import ek1

state = ek1.alarm(0x2d)
assert state.active and state.priority == 3 and state.group == 1
slots = ek1.messages(Path("/path/to/msgdata.dat").read_bytes())
print(len(slots))
```

## Alarms and message history

| Field | Mask | Evidence |
| --- | --- | --- |
| Active | `0x01` | Matched event state and the active list for 21 objects |
| Unacknowledged | `0x02` | Ounet XML mapping. Seen briefly on alarm entry; acknowledgement transition untested |
| Priority | `0x1c` | Shift right 2. Matched severity and property 538 for 21 objects |
| Group | `0x1e0` | Shift right 5. Matched property 613 for 21 objects |

[Changing group and priority separately](research/LIVE-2026-12-27.md#alarm-group-and-priority)
on one inactive alarm confirmed that `0x40` contributes 2 to the group number.
The [remaining groups](research/LIVE-2026-12-29.md#base-io-alarm) confirmed
that `0x80` contributes 4 and `0x100` contributes 8. Keep the high byte.

Testing bit 3 alone counted ten active alarms when five were active. Bits
`0x08` and `0x20` belong to the priority and group fields (`0x2D` is active,
priority 3, group 1). They do not mean "unacknowledged" or "enabled".
For objects 38600714 through 38600724, the third and fourth big-endian
32-bit words in the 44-byte type 24 body of property 83 matched entry
and exit delay in seconds on all eleven corresponding blocks. Pass the
body without its RPC header to `alarm_delays`. One menu delay was a computed
output, with 10 minutes multiplied by 60 to give 600 seconds.

On the factory application, [both delays were written and restored](research/LIVE-2026-12-27.md#alarm-delay-writes)
on base I/O alarm 38600704. The EK1 helper above covers the eleven
application alarms only.

Two message log samples each contained six 272-byte slots. The object ID
is little-endian at byte 8. UTF-8 text starts at byte 25 and ends at the
first NUL. Preserve repeated events and discard trailing stale bytes.
Slot order does not establish chronology. The RPC history is a separate
source. Its timestamps can span controller clock corrections. The
[RPC menu decoder](research/LIVE-2026-12-29.md#active-alarms-and-history)
preserves repeated references and checks that the columns align.

## Calendar comparison

Two heating schedules and ten routing schedules each exposed three
120-register blocks. All 36 blocks were marked read-only in the Modbus map.
Each block contains 30 four-word records.

| Property | Meaning | Observed baseline |
| --- | --- | --- |
| 604 | Weekly | All records `0,0,0,65535` |
| 543 | Exception calendar | All records `0,0,255,0` |
| 588 | Special days | First record `127,0,0,0`, remaining records as weekly |

`calendar_changes(prop, registers)` returns zero-based offsets in records.
It compares each slot to its own baseline so a change in the second record
cannot redefine the reference. Differences do not prove an active schedule.
For all twelve exception calendars the complete property reply contained
three XDR words (2, 1, 20) followed by 84 zero bytes. The helper
`empty_exception_calendar` recognizes only that exact reply and the observed
object range. The blocks accept Modbus writes although the map marks them read-only. The
[2026-12-22 update](research/STATUS-2026-12-22.md#time-programs) describes the record format.

## Application and control loops

The application export contained 18 applications, 211 blocks of 46 types and
2,092 pin entries. Excluding zero object IDs left 1,689 entries referencing
1,358 distinct object, property and index tuples. The 242 menu setting rows
covered 219 distinct targets. Only 95 matched the 99 Modbus setpoints
directly. The other four setpoints fed cooling threshold and three PID
derivative inputs.

The heating loops ran on configured 200 ms periods and domestic hot water on
100 ms. On both heating loops a sensor fault drove Hold and a selector
substituted the supply target for the measurement. Check sensor validity
even when the displayed error is zero. No Hold input was connected on the
hot water block. Actuator demand alone cannot confirm physical position.

Both heating loops used slots 0–23 of a storage block indexed by hour.
The mean of those slots agreed with both 24-hour outputs within 0.001 °C.
The fallback outdoor value was in use. These slots have no independent
date stamps. Physical calibration and full PID dynamics remain unverified.

## Validation boundaries

The 158 writable map entries were exercised in a local register model.
Selected scalar changes were separately read back and restored on the
controller. Model coverage does not confirm hardware write support. Reading
a value back after a reboot has not been recorded.

A settings export cannot restore panel firmware. The integrated display start
image is part of the display firmware. It was replaced and verified on the
physical panel with the manufacturer's display update procedure, as described in
[display/README.md](display/README.md). Recovery uses the same procedure with the
vendor firmware file.

The [display and LCD tests](research/DISPLAY-2026-12-31.md) separate the
menu data read over Ethernet from the pixels produced by the display board.
They include offline checks for the 240 × 64 grayscale format.

Run the offline suite with
`python3 -m unittest discover -s tests -p 'test_ouflex*.py'`.
