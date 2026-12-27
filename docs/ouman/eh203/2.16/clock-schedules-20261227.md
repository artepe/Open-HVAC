# EH-203 2.16 clock, weekday and schedules

[EH-203 research index](../README.md) · [Write tests](writes-20261227.md) · [2.16 bench report](README.md) · [Native protocol](../../EH203_RS232.md)

One isolated controller, build `Sep 16 10`, 27 December 2026. No sensors and no
loads were connected. IDs and offsets are decimal, offsets count from the first
byte after the address. Every setting was put back and all 539 comparison bytes
matched after each test. The clock and the weekday were left at the right time.

## Setting the clock

A write to ID 2 sets the date and time: year (two bytes), month, day, hour,
minute and second, one plain binary byte each.

* **It repaired the invalid clock.** Before the first write ID 2 returned
  `08 20 50 55 52 7b 2b`, which is not a date. After it, IDs 2 and 3 returned the
  written time and ran on.
* **The seconds follow later.** The controller shows its own seconds until its
  next minute change. It then takes over the time from the clock chip, where the
  written seconds are. A readback right after the write can differ from the
  written seconds by up to a minute. Check again a minute later.
* **The weekday is not set.** It is a counter of its own, see below.

The controller changes to and from summer time by itself. In each case below the
clock was set ten seconds before the change and the weekday to match the date:

| Clock set to | Next | Weekday |
| --- | --- | --- |
| Saturday 26 December 2026, 23:59:50 | 27 December, 00:00 | 6 → 0 |
| Friday 31 December 2027, 23:59:50 | 1 January 2028, 00:00 | 5 → 6 |
| Sunday 28 February 2027, 23:59:50 | 1 March, 00:00 | 0 → 1 |
| Monday 28 February 2028, 23:59:50 | 29 February, 00:00 | 1 → 2 |
| Sunday 28 March 2027, 02:59:50 | 04:00, summer time begins | 0 |
| Sunday 31 October 2027, 03:59:50 | 03:00, summer time ends | 0 |

The October night was not followed to the next full hour, when the clock must not
go back again.

## The weekday is a separate counter

ID 40 holds the weekday: 0 for Sunday, 1 for Monday, up to 6 for Saturday. ID 52
shows the same value. Two dated captures fit this, Friday 27 November (2.15,
value 5) and Thursday 17 December (2.18, value 4).

* **A write to ID 2 does not change it.** With the date set to a Saturday, the
  counter still read 1.
* **It moves on by one at midnight.** When that Saturday changed to Sunday, it
  went from 1 to 2.
* **The schedules follow this counter, not the date.** With Sunday 27 December in
  the clock and 2 in the counter, one event for Sunday and one for Tuesday were
  set to the same minute. Only the event for Tuesday took effect.
* **It can be written to ID 40.** The value 7 was acknowledged and stored as 0.
  ID 52 followed. A write to ID 52 was rejected.

A client that sets the clock and leaves the weekday alone can make night
reductions and relay times run on the wrong days. The keypad menu also has the
weekday as a field of its own, see page 13 of the
[manual](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=13).

## How the schedules run

Events written over RS-232 were carried out. IDs 4–7 hold the heating and DHW
events and IDs 8–11 the relay events. An even block has the times in minutes and
the next odd block has the weekdays and types,
[laid out like this](../../EH203_RS232.md#field-interpretation). In the weekday byte bit 0
is Monday and bit 6 is Sunday.

The night reductions of both circuits were set to 5 °C and both relays to weekly
control, ID 44 [9] and [10] = 1. The relay bits are in ID 45 [1].

| Event | Type | Written to | What changed at that minute |
| --- | --- | --- | --- |
| L1 reduction on / off | `10` / `20` | IDs 4 and 5 | ID 15 [4] 0 → −5 → 0, target 65 → 60 → 65 °C |
| L2 reduction on / off | `11` / `21` | IDs 4 and 5 | ID 15 [19] 0 → −5 → 0, target 42 → 37 → 42 °C |
| Relay 1 on / off | `13` / `23` | IDs 8 and 9, and IDs 10 and 11 | Mask 08 hex set, then cleared |
| Relay 2 on / off | `14` / `24` | IDs 8 and 9 | Mask 10 hex set, then cleared |

* **Allow some seconds around the minute.** The relay bits changed 2 to 4 seconds
  before the full minute, and the heating targets between 3 seconds before and
  7 seconds after it.
* **The latest event of the past week decides.** On Sunday at 18:06 the L1 table
  held "on" for Sunday 18:08, "off" for Sunday 18:10 and "on" for Monday 18:12.
  The reduction started 24 seconds after the write, before the first event of the
  day. An "on" event that was written two minutes after its own time also started it.
* **Changes count within a minute.** Written or deleted events took effect 23 to
  53 seconds after the write. Deleting the events ended a reduction that was on.

An "on" event without an "off" event would therefore keep a reduction or a relay
on until something changes it. That follows from the rule and was not tested over
a whole week.

## Relay timers

IDs 58 and 59 hold the override of relay 1 and relay 2. Byte 2 `30` hex switches
the relay on for a time, and the low 12 bits of bytes 2–3 are the minutes left.
Both relays were on weekly control.

| Written | Minutes left | Relay bit in ID 45 | Back to `00 00 00 00` |
| --- | --- | --- | --- |
| ID 58, `00 00 30 02` | 2, then 1 after 29 s | Set at the first reading, cleared at the end | after 90 s |
| ID 59, `00 00 30 01` | 1 | Set at the first reading, cleared at the end | after 26 s |

The minutes count down at the controller's minute change, not from the moment of
the write. A timer of N minutes therefore runs for between N − 1 and N minutes.
Write one minute more if the relay must stay on for at least the given time.

## Change codes in the status byte

Bits 3–5 of the status byte are 0 in most replies. The first reply after each of
the 17 accepted writes to IDs 2 and 40 carried code 5. None of the 239 accepted
writes to other blocks on the same day was followed by a code.

Code 5 also marks a new event in ID 46, and successive replies after a restart
carry 1 to 7, [as seen before](followup-20261222.md#status-byte). More replies with
code 5 or 7 came within a minute after a clock or weekday change, for example
around midnight. What the codes stand for is still not known.

## One-off values

In two of 1,012 readings ID 15 [1] was 70 instead of 0, each time in a single
reply with a correct checksum. The L1 supply maximum in ID 12 [4] was also 70, so
this may be a value from the middle of the calculation. The targets in the same
replies were right. Read a value twice before acting on it.
