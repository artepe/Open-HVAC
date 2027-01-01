# EH-203 2.16 · room correction, target timing and repeated seconds

[Research index](../README.md) · [Read inventory](reads-20261230.csv) · [Checks](../../../../tests/test_eh203_delay_216.py) · [Outdoor delay and rounding](delay-20261230.md)

The same EH-203 2.16 (Sep 16 10) answered 1,755 native reads in five
sessions on 30 December 2026. All replies had valid checksums, addresses,
status and lengths. No writes, event reads (46) or alarm acknowledgements
were sent. The two full passes covered the same 66 previously responsive
IDs, 856 bytes in all. All 549 bytes in 26 settings, input and control
blocks matched the 29 December baseline. The new panel then completed a
separate 42-request read-only cycle. Only the time in ID 2 differed from
the final pass among those blocks.

## Correction before target

[Consecutive states](room-states-20261230.csv) · [Transition windows](room-transitions-20261230.csv)

The outdoor and both heating supply readings carried sensor fault markers.
These are **calculated targets** on a single controller. Both circuits were
in automatic mode. The stored room bus inputs were 22.5 and 22.0 °C, both
setpoints 21.5 °C. A bus value can outlive its source. The controller's
curve contributions in ID 15 held at 65 and 42 °C. Apart from the two
curve, two room and two target bytes, all bytes in ID 15 were zero.

| Session | Circuit | Room term, °C | Target, °C | Replies in between | Delay bounds, s |
| --- | --- | --- | --- | ---: | --- |
| 1 · 29 Dec | L1 | −5 → −6 | 60 → 59 | 28 | 134.855–145.130 |
| 2 · 30 Dec | L1 | −4 → −5 | 61 → 60 | 28 | 124.861–134.409 |
| 2 · 30 Dec | L2 | −2 → −3 | 40 → 39 | 111 | 265.423–270.519 |

In each case the room term changed first. The target stayed one degree
above the sum for several minutes. Each transition is bracketed by the
request for the last old value and receipt of the first new value. Times
in the two tables are milliseconds relative to the first ID 15 request in
that session. The earlier request times are reconstructed using logged
response durations. Residual = target − curve − room.

Before the L2 change, the L1 delay suggested a prediction of twice that
interval for the half-sized room error, 249.722–268.818 s. The intervals
overlap. A common half-degree threshold with separate rounding of signed
and positive values could explain the residual. The exact timing model
failed. Using the L1 room transition A and lag D, neither A + 4.5D nor
A + 5D was late enough for L2. No common start or integration rate was
established. Do not replace the target with a sum of the displayed terms.

## The seconds counter goes backwards within the minute

[600 clock observations](clock-20261230.csv) include 480 from ID 2 and
40 each from 3, 36 and 38. The minute is relative to the first clock
sample. RX milliseconds use the host monotonic clock. All ten observed
minute boundaries were preceded by a backward step of one to three seconds
in the same minute, also when using only ID 2. The raw second reached 60
twice. ID 3 even showed 60 followed 574 ms later by 57 from ID 2 in the
same minute. The first through tenth observed minute changes averaged
60.047 s per minute. A short reversal does not imply a long-term clock
drift. Use host timestamps for elapsed intervals.

## Other changes

* The first seven status bytes were 0E, 16, 1E, 26, 2E, 36 and 3E hex,
  then 06. The sequence continued across closing and reopening the port
  with a 16.487 s gap. There is no independent power-on timestamp.
* Relative to the 29 December comparison pass, IDs 2, 3, 36, 38, 40, 52,
  15 and 57 differed. The weekday moved from 2 to 3. ID 57 changed from
  03 E8 hex in the prior observations to 00 00 in all 27 reads. ID 56
  stayed zero. The gap prevents assigning this change to a date boundary,
  restart or other cause. Its interpretation remains open.
* IDs 29, 31, 53, 55, 62, 100 and 101 had eight observations each. ID 53
  stayed at 00 FF, the others at zero. No function follows from constancy.
