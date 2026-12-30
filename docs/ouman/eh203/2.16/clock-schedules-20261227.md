# EH-203 2.16 clock, weekday and schedules

[EH-203 research index](../README.md) · [Write tests](writes-20261227.md) · [2.16 bench report](README.md) · [Native protocol](../../EH203_RS232.md)

One isolated controller, build `Sep 16 10`, 27 December 2026. No sensors and no
loads were connected. IDs and offsets are decimal, offsets count from the first
byte after the address. Every setting was put back and all 539 comparison bytes
matched after each test. The clock and the weekday were left at the right time.
The DHW drive in ID 51 is not a setting, and it [did not come
back](#a-dhw-boost-did-not-end-at-its-off-event).

[Later read-only tests](followup-20261229.md#four-clock-fields-went-backwards)
show the timestamp falling by 1–3 s near minute boundaries without a clock
write. Keep the host receipt order when comparing replies.

## Setting the clock

A write to ID 2 sets the date and time: year (two bytes), month, day, hour,
minute and second, one plain binary byte each.

* **It repaired the invalid clock.** Before the first write ID 2 returned
  `08 20 50 55 52 7b 2b`, which is not a date. After it, IDs 2 and 3 returned the
  written time and ran on.
* **The seconds follow later.** The controller shows its own seconds until its
  next minute change and then takes over the time of the clock chip. A readback
  right after the write can therefore be wrong by up to a minute. In 13 of 15
  writes the right seconds came at that minute change.
* **Two writes failed.** A clock that was 29 seconds behind was then 31 seconds
  ahead, and stayed so. One of two New Year changes also kept the old seconds. The
  reason is not known. In the first case a time one hour ahead, followed at once by
  the right time, put the clock right.
* **The weekday is not set.** It is a counter of its own, see below.
* **Write the weekday first, then the clock.** Twice the weekday was written five
  seconds after the clock, before the minute change. The new seconds never came,
  and the clock stayed about 4 and 31 seconds behind.
* **The second can be 60.** ID 2 showed it twice in 796 readings, just before a
  minute change, for example 19:42:60.

To set the time, write the weekday to ID 40, then the clock to ID 2, and read ID 2
again after the next minute change. If it is still wrong, write the clock again.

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

Night reductions and relay events written over RS-232 were carried out. IDs 4–7
hold the heating and DHW events and IDs 8–11 the relay events. An even block has the
times in minutes and the next odd block has the weekdays and types, [laid out like
this](../../EH203_RS232.md#field-interpretation). In the weekday byte bit 0 is
Monday and bit 6 is Sunday.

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

## A DHW boost did not end at its off event

ID 16 [4] is the amount of the DHW boost, and event types `12` and `22` switch it
on and off. The manual calls it HW increase, an anti-bacteria function of 0 to
25 °C ([pages 14](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=14)
and [23](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=23)). Two boosts
were written as events. Both started at their minute, and neither ended at its
"off" event two minutes later. The table shows the DHW drive in ID 51:

| Phase | Boost of 5 °C | Boost of 2 °C |
| --- | --- | --- |
| Amount set, no events yet | 30 %, steady | 0 %, steady |
| After the "on" event | +0.39 % per second | +0.15 % per second |
| After the "off" event | +0.39 for 40 s, up to 96 % | +0.15 for 3 minutes |
| After the events were deleted | Not followed | +0.15 for 80 s |
| After the amount was set back to 0 | Not followed | +0.15, up to 100 % |
| After each of seven short DHW input routes | Not followed | Down by 5 to 50 points in a few seconds, then +0.15 again |

The speed fits the settings of the DHW controller in ID 16. With a P band of 70 °C
and an I time of 18 s, a lasting difference of 5 or 2 °C gives 0.40 or 0.16 % per
second. The controller went on as if the water were still too cold by the amount of
the boost. No other block showed that the boost was still on.

**Nothing that was tried ended the second boost**: deleting its events, the amount 0,
input routes, other dates in the clock, an L1 night reduction, and an "on" event
with the amount 0. The drive was still rising 49 minutes after the "off" event, when
the tests ended. The first boost did end: the drive stood at 0 % when it was read
again 45 minutes later. What ended it is not known.

*Later the same evening:* the drive was at 100 % one hour and forty minutes after the
"off" event. When the controller then [restarted](bus-measurements-20261227.md#what-the-restarts-showed),
it went back to 30 %, where it had been before the tests. A restart is so far the
only thing seen to end a boost.

**Do not write a DHW boost to a controller that heats real water.** No DHW sensor
was in use here, ID 17 [5] was `0C`, so no measurement could stop the drive. That
may be the whole reason, but the end of a boost has not been tested with a sensor.
One that stays on can make the tap water too hot, and the DHW alarm limit rises
with it (page 23 of the manual). The night reductions and the relays ended as they
should.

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
the 29 accepted writes to IDs 2 and 40 carried code 5. None of the 286 accepted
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
