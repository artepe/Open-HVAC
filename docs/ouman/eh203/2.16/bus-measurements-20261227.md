# EH-203 2.16: outdoor and room temperatures from the serial line

[EH-203 research index](../README.md) · [Supply calculation](../calculation-216.md) · [Write tests](writes-20261227.md) · [Clock and schedules](clock-schedules-20261227.md) · [Native protocol](../../EH203_RS232.md)

The EH-203 can take its outdoor temperature and the L1 and L2 room temperatures
from a client on RS-232 instead of a sensor. The heating curves and the room
compensation then follow the written values. The manual calls these [net
measurements](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=38) and
describes them for Ouman's bus adapters. They also work on the plain serial line.

One isolated controller, build `Sep 16 10`, 27 December 2026. No sensors and no
loads were connected. IDs and offsets are decimal, offsets count from the first
byte after the address. All settings were put back and compared after the tests.

> **Use `0B` only for the measurements in the first table.** With `0B` for the DHW
> supply or the DHW circulation the controller [kept
> restarting](#a-wrong-route-makes-the-controller-restart), and the setting was still
> there after every restart.

## Give the controller a temperature

1. Write the temperature to the measurement's own block: two bytes, signed, high
   byte first, in 0.01 °C. An old number there would be used at once in step 2.
2. Read ID 17, set the measurement's byte to `0B` and write the whole block back.
3. Read both blocks again and compare them with what was sent.
4. Write the temperature again when it changes, and after every restart.

| Measurement | Byte in ID 17 | Write the value to | Where the controller shows it |
| --- | ---: | ---: | --- |
| Outdoor temperature | 1 | ID 19 | ID 18 |
| L1 room temperature | 3 | ID 22 | ID 21 |
| L2 room temperature | 8 | ID 28 | No block shows it, only its effect in ID 15 [16] |

* **The controller keeps tenths.** Hundredths are cut off: 5.96 was stored as
  5.90, and −5.96 as −5.90.
* **It is used within seconds.** The new outdoor temperature was in ID 18 two seconds
  after the write. The new targets were in ID 15 after 4 to 9 seconds.
* **A measurement cannot be written directly.** ID 18 rejected a write, also with
  the serial line as its source.
* **The serial line can replace a selected input.** Byte 1 went from `00`, input 1, to
  `0B`, and the written value was used. No sensor was connected to the input. The keypad
  of a 2.15 unit [refused the same change](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/docs/PARAMETER_MAP.md)
  while the input was in use.

These frames gave the test unit an outdoor temperature of −10.00 °C. Its ID 17 had
no sensors at all, `0C` in every place, so do not copy the second frame:

```text
02 82 04 00 13 FC 18 AD
02 82 21 00 11 00 0B 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 0C 63 63 0C 00 00 00 00 00 00 00 00 00 00 00 45
```

## An old value stays in use

The controller does not notice that the client has stopped. An outdoor temperature
written once was still in use 32 minutes later, when the test ended.

* **Removing the route does not remove the value.** With byte 1 back at `0C` the
  controller still used the last 5.00 °C almost three minutes later. Before the
  tests, with nothing routed, it had shown the fault marker `86 5A` and calculated
  with 0 °C.
* **The fault code cannot be written exactly.** `86 5A` written to ID 28 was stored as
  `86 5C`, because the hundredths are cut off. What the controller does with that value
  has not been tested.

## What the controller does with the values

### Heating curves

Both heating curves followed the written outdoor temperature from −40 to +35 °C. The
controller rounds it to a whole degree and goes on along a straight line past the
outer points of the curve. At −40 °C the L2 curve of 84, 42 and 20 °C asked for
126 °C, and only the maximum supply temperature, 70 °C, held the target back. **A
wrong value from the client can therefore raise the supply temperature to its upper
limit.** The [calculation page](../calculation-216.md#curves-at-other-outdoor-temperatures)
has the table and a function that gives every measured value.

### Outdoor delay

The outdoor delay is ID 12 [19] for L1 and ID 14 [15] for L2, in hours. The controller
averages the outdoor temperature over it. In ID 15 the curve term follows the new
temperature at once, and the delay term, [7] for L1 and [22] for L2, takes it back to the
curve at the average.

The outdoor temperature was changed once from +10 to −20 °C, with 1 h delays:

| Minutes after the change | Average | L1 curve and delay | L2 curve and delay |
| ---: | ---: | --- | --- |
| 0.2 | +10 °C | 75 − 40 = 35 °C | 84 − 53 = 31 °C |
| 6 | 0 °C | 75 − 30 = 45 °C | 84 − 42 = 42 °C |
| 16 | −10 °C | 75 − 15 = 60 °C | 84 − 21 = 63 °C |
| 23 | −14 °C | 75 − 9 = 66 °C | 84 − 13 = 71 °C |
| 32 | −17 °C | 75 − 5 = 70 °C | 84 − 6 = 78 °C |

The average moved once a minute. It behaved like an exponential average with a time
constant of a quarter of the set delay, here 15 minutes. Rounded to tenths, that gives
31 of the 32 minute values, and the last one is 1 °C off. After a quarter of the set
time 63 % of a change has come through, and after the whole time 98 %. With a 2 h delay
the first two minutes fit the same rule.

### Room compensation

The room term is ID 15 [1] for L1 and [16] for L2. Both setpoints were 21.5 °C (ID 13
[1] and [11]) and both ratios 4.0 (ID 12 [7] and ID 14 [10]). With no room delay:

| Room temperature | Room term, both circuits |
| ---: | ---: |
| 19.5 °C | +12 °C |
| 21.5 °C | +4 °C |
| 23.5 °C | −4 °C |

One degree changed the target by 4 °C, as the ratio says. But the term would be zero at
22.5 °C, one degree above the setpoint, for this series. The
[29 December crossover](room-20261229.md) instead gave −4 °C on L1
and −2 °C on L2 at the setpoint. The offset can change.

* **The room delay works like the outdoor delay.** With 0.5 h in ID 12 [20], a time
  constant of 7.5 minutes gives all 21 minute values after a change from 21.5 to 19.5 °C.
  With 0 h the new temperature counts at the next minute update.
* **Switching the route on can raise the target for up to a minute.** Until the next
  minute update the room term was +74 °C, with 12, 13 and 21.5 °C alike, and only the
  maximum supply temperature held the target back.

### Wind and sun: no effect found

The manual lists wind and sun among the measurements that can come from the net. With
`0B` in bytes 11 and 12 of ID 17 the controller stored the values written to IDs 30 and
32, 5000 and 100, but neither supply target changed. IDs 29 and 31, where the values
might have been shown, stayed at 0.

The size of the wind effect is a setting, 0 °C from the factory, and its place is not
known. Bytes 6, 17 and 18 of ID 12 and bytes 6, 13 and 14 of ID 14 are zero and have no
name. Each was set to 4 in turn, for wind and for sun, without any effect. The roles of
IDs 30 and 32 therefore stay open. The later [register comparison](followup-20261229.md#register-comparison)
places possible gain bytes elsewhere. They stayed zero throughout these tests.

One hint for the next attempt: on a 2.15 unit ID 30 held
[13961](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/tests/fixtures/eh203_215/pre_reset_pass1.json)
on the day when its display showed a
[wind of 96.1 m/s](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/docs/PARAMETER_MAP.md)
without any source. 1396.1 ends with the same digits, so the unit may be 0.1 m/s.

### Summer stop of the pump

Relay 1 was set to control the heating pump: 5 in ID 44 [10], and the outdoor limit in
ID 44 [8]. ID 45 [1] bit 3 was set while the pump would have been stopped.

* **The stop indication appeared quickly.** With a 19 °C limit, the bit
  still indicated run at 19.0 °C. It indicated stop about two seconds
  after the client supplied 19.1 °C.
* **The run indication returned more than 1 °C below the limit.** With
  a 19 °C limit it remained stopped at 18.0 °C and indicated run at
  17.9 °C. With a 17 °C limit those values were 16.0 and 15.9 °C.
* **The outdoor delay did not prevent the change.** With a 2 h delay,
  25 °C produced a stop indication within two seconds. With the average
  still at 25 °C, an input of 10 °C produced a run indication at the
  next minute update. The [manual](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=23)
  describes control by the average.

The [timing review of all 2,071 readings](followup-20261229.md#pump-indication-within-a-minute)
found two returns to run separated by a stop within a single minute.
The threshold evidence still holds, but the indication can return to
run more than once a minute. Physical relay contacts and motor operation
were not measured.

## A wrong route makes the controller restart

With `0B` for the DHW supply (byte 5) or the DHW circulation (byte 6) the
controller stopped answering about 10 seconds after the write. It was silent for
about 7 seconds, and then its status counter started again from 1 [as after a
power-up](followup-20261222.md#status-byte). With byte 5 this happened twice, 11
seconds apart. With byte 6 it went on about every 11 seconds. Between two restarts
the controller answered for only three to four seconds, and in one of those
gaps the original ID 17 was written back. One more restart followed, and then the
controller ran normally. There were 15 restarts in all.

| Byte in ID 17 | Measurement | With `0B` |
| --- | --- | --- |
| 1, 3, 8 | Outdoor, L1 room, L2 room | Works, see above |
| 11, 12 | Wind, sun | Accepted, but [no effect was found](#wind-and-sun-no-effect-found) |
| 4 | L1 return | Counts as 0 °C, so ID 15 [11] adds 20 °C to protect the return |
| 2, 9, 10 | L1 supply, free measurement, unknown | No change within 20 seconds |
| **5, 6** | **DHW supply, DHW circulation** | **The controller restarts** |
| 7, 13–19 | L2 supply and others | Not tested |

The route is a stored setting and was still there after each restart. A client that
writes ID 17 must therefore be able to put the original block back.

## What the restarts showed

The 15 restarts were not planned, but they show what the controller had stored.

* **A written setting is stored within seconds.** The route in ID 17 had been written
  about ten seconds before the first restart, and it was still there after all of them.
  The weekday was right and the clock was within about a second, both set over RS-232
  the same evening. The other settings also held what had been written last, except the
  relay events and timers below.
* **Old relay events came back.** At 18:06 events had been written to IDs 8 and 9.
  They were cleared through IDs 10 and 11, which [show the same
  events](writes-20261227.md#sixteen-relay-slots), and all four blocks read zero.
  After the restarts the times and types were there again, without weekdays. One
  explanation is that the controller stores the blocks separately and that only its
  working memory overlaps. Clear an event in the block in which it was written. Whether
  that also clears the stored copy has not been checked with another restart.
* **An ended relay timer leaves its mode.** IDs 58 and 59 had gone back to
  `00 00 00 00` when the timers ended. After the restarts both read `00 00 30 00`, an
  on timer without minutes. The relays were unused, so its effect is not known.
* **A restart ended the DHW boost.** The drive in ID 51 was still at 100 % after the
  [boost of that evening](clock-schedules-20261227.md#a-dhw-boost-did-not-end-at-its-off-event),
  and at 30 % after the first restarts.
* **The written temperatures survived.** IDs 19, 22, 28, 30 and 32 kept their values.
  A power cut may be different: a public
  [2.15 capture](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/tests/fixtures/eh203_215/pre_reset_pass1.json)
  holds numbers such as 13961 and −18784 in these blocks, although no measurement
  used them. Write the temperature again after every restart.
