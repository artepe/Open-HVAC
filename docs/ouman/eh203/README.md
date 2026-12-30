# Ouman EH-203 research

The EH-203 exposes a native serial interface. This section separates measurements
on two firmware builds from interpretations that still need a working sensor
or a physical output measurement.

| Start here | What you will find |
| --- | --- |
| [Alarm handling](alarms.md) · [Status counts](status-counts.csv) | Trend status predicate, ID 46 hypotheses, experimental Home Assistant diagnostic and limits |
| [2.16 bench report](2.16/README.md) | All three series, hardware evidence, sensor faults, settings, operating modes, relays, tuning, clock, alarms and unresolved questions |
| [2.16 RS-232 survey](2.16/survey-20261229.md) | [256 parameter IDs](2.16/ids-20261229.csv), [1,282 payload positions](2.16/bytes-20261229.csv), proposed fields and event timing |
| [2.16 follow-up](2.16/followup-20261229.md) | [Room input swap](2.16/room-20261229.md), clock rollbacks, pump timing, open fields and [reply status](2.16/status-20261229.md) |
| [2.16 write tests](2.16/writes-20261227.md) | Individual field changes, linked bytes and restoration checks on the isolated controller |
| [2.16 clock, weekday and schedules](2.16/clock-schedules-20261227.md) | Setting the time and the weekday, what a schedule does and when, relay timers |
| [2.16 temperatures from the serial line](2.16/bus-measurements-20261227.md) | Giving the controller an outdoor or room temperature over RS-232, what it does with it, and what survives a restart |
| [Write status by block](#write-status-by-block) · [Linked bytes](2.16/linked-bytes.csv) | What has been written on 2.16, what Open-HVAC writes, and the 11 settings stored in two blocks |
| [2.16 transport follow-up](2.16/transport-20261221.md) | Address aliasing, frame boundaries, USB timing, startup and hardware investigation |
| [2.16 board test points](2.16/test-points-20261222.md) | TTL results, passive I²C captures and the evidence for address `0x68` |
| [2.16 supply calculation](calculation-216.md) | Byte offsets for L1 and L2, the shared curve mode, interpolation, curves from −40 to 35 °C and update delays |
| [2.16 measurements](2.16/README.md#data-dictionary) | Ten tables covering 4,453 exchanges, 71 regular IDs, 88 field candidates, test outcomes and 1,771 calculation samples |
| [2.18 serial research](../EH203_RS232.md) | Wiring, framing, original 2.18 experiments, evidence from the Windows tools, and the virtual display |
| [Common field map](fields.csv) · [License notice](NOTICE.txt) | Prior field definitions, data types, units, scales and provenance |
| [Offline decoder and estimator](../../../tools/eh203_calculation_216.py) · [Tests](../../../tests/test_eh203_calculation_216.py) | Build-checked decoding of stored replies and the curve at any outdoor temperature |
| [Panel documentation](../../../tools/eh203_panel/README.md) | Running the existing display |

## Findings for integrators

* **Use ID 15 offsets 14 and 26 for the calculated targets on the tested 2.16 build.**
  Offset 15 tracked the L2 curve contribution. The reported terms can differ from
  the target by a degree even with no visible limiting. This happened
  in [41 consecutive L2 replies](2.16/room-20261229.md#later-observations-without-writes).
* **Keep the host's capture order.** [All four serial clock fields](2.16/followup-20261229.md#four-clock-fields-went-backwards)
  went backwards near a minute boundary. Controller timestamps can repeat.
* **Read both curves after a mode change.** A change in one circuit affected
  the other. The intermediate temperatures changed later than the mode flags.
* **Allow time for the calculation to settle.** A single response can contain
  a new L1 term alongside an old L2 term. Repeated reads can still show the
  previous pair.
* **Keep ID 46 out of routine monitoring.** Reading it clears the unread flag,
  as described in the [22 December follow-up](2.16/followup-20261222.md#event-in-id-46).
  A sensor fault, a calculated target, a drive command and a
  measured temperature are different quantities.
* **Support is build-specific.** The 2.16 experiments add offline research tools.
  Live profile support and the panel's write permissions are unchanged.
* **Treat linked bytes as one setting.** Eleven settings are stored in two blocks.
  A write to one copy changes the other, so a cached block can be out of date
  although nothing was written to it. See [which blocks to read again](#linked-blocks).
* **Compare the stored bytes, not only the acknowledgement.** One relay schedule
  write was acknowledged although the controller stored something else.
* **Set the weekday first, then the clock.** The schedules follow a weekday
  counter in ID 40, not the date in ID 2. A weekday written right after the clock
  can undo the new seconds. Check the clock again after its next minute change. See
  [setting the clock](2.16/clock-schedules-20261227.md#setting-the-clock).
* **Do not write a DHW boost.** On a unit without a DHW sensor the drive began to
  open on time but did not stop at the "off" event. See [the DHW
  boost](2.16/clock-schedules-20261227.md#a-dhw-boost-did-not-end-at-its-off-event).
* **The outdoor and room temperatures can come from the serial line.** Write the value to
  ID 19, 22 or 28 and then route the measurement with `0B` in ID 17. The controller [does
  not notice when the values stop](2.16/bus-measurements-20261227.md#an-old-value-stays-in-use),
  and one outdoor value above the summer limit produced a [pump stop
  indication](2.16/bus-measurements-20261227.md#summer-stop-of-the-pump) in about two seconds.
  Two [returns to run](2.16/followup-20261229.md#pump-indication-within-a-minute)
  can occur within the same minute.
* **Never route a DHW measurement that way.** The controller [restarted every 11
  seconds](2.16/bus-measurements-20261227.md#a-wrong-route-makes-the-controller-restart) until ID 17
  was put back.
* **Settings written over RS-232 survive a restart.** Clear a relay event in the block in
  which it was written, otherwise its [stored copy comes
  back](2.16/bus-measurements-20261227.md#what-the-restarts-showed).
* **Do not count on 28 relay events.** On the tested unit IDs 8–11 kept 16 apart.
  The heating and DHW blocks 4–7 kept all 28.
* **Do not take one accepted value as the allowed range.** The 27 December tests
  used one value per field. They do not show the limits, the unit or what the
  setting does to the heating.
* **Check the drive indication separately.** ID 49 went from 0 to 2 when the L1
  motor type was changed, and to 4 when it was restored. It was still 4 about
  six minutes later with the motor type back at 0.

## Write status by block

One isolated EH-203, 2.16, build `Sep 16 10`, 18–29 December 2026. IDs, offsets
and mode codes are decimal. Override codes are hexadecimal. In the test series
every accepted change was read back and restored, except the clock and the
weekday, which were left at the right time. No physical output was measured.

| ID | Content | Written on the bench | Open-HVAC writes it |
| --- | --- | --- | --- |
| 12, 13, 14, 16, 44, 47, 65, 66 | The 88 mapped settings | All 88 fields, [field by field](2.16/write-coverage-20261227.csv) | 21 setpoints, from the [browser panel](../../../tools/eh203_panel/README.md#changing-settings) |
| 42 | Operating modes | L1 and L2 codes 0–5, DHW codes 0 and 4–7 | No |
| 58, 59 | Relay 1 and relay 2 override | Byte 2: `10` on, `20` off, `00` automatic. On and off timers were accepted. The on timers [ran to the end](2.16/clock-schedules-20261227.md#relay-timers). | No |
| 43 | Digital input roles | Role 2 on each input, roles 4, 5 and 6 on Dig3 | No |
| 17 | Input routing (partial) | Offsets 8, 9, 11 and 19. Code `0B`, the serial line, at offsets 1, 3, 8, 11 and 12. **At offset 5 or 6 it makes the controller [restart](2.16/bus-measurements-20261227.md#a-wrong-route-makes-the-controller-restart).** | No |
| 19, 22, 28 | Outdoor, L1 room and L2 room temperature from the serial line | [Written and used by the controller](2.16/bus-measurements-20261227.md), [room inputs swapped and restored](2.16/room-20261229.md) | No |
| 30, 32 | Probably wind and sun from the serial line | Written, no effect seen | No |
| 8–11 | Relay schedules | 16 events: slots 1–10 of IDs 8 and 9 and slots 1–6 of IDs 10 and 11. **A write that also filled slots 11–14 was not stored as sent.** | No |
| 4–7 | Heating and DHW schedules | All 14 times and types in each pair. Night reductions were [carried out](2.16/clock-schedules-20261227.md#how-the-schedules-run). A DHW boost started, but [its "off" event did not end it](2.16/clock-schedules-20261227.md#a-dhw-boost-did-not-end-at-its-off-event). | No |
| 49, 50, 51 | L1, L2 and DHW drive | One write to each, rejected | No |
| 2 | Date and time | [Set and kept running](2.16/clock-schedules-20261227.md#setting-the-clock) | No |
| 40, 52 | Weekday | Set through ID 40. A write to ID 52 was rejected. | No |

**Keep relay schedules 8–11 read only.** Fourteen times were sent to the empty
ID 8 and acknowledged. Three of them came back changed to 1439 (23:59), and
IDs 9, 10 and 11 changed without being written. Restoring ID 8 cleared all
four blocks. Later writes with slots 11–14 empty were stored exactly. They
showed that slots 7–10 of IDs 10 and 11 are slots 1–4 of IDs 8 and 9. A 2.15
controller did not have this overlap, so it belongs to version 2.16 or to this
unit. See the
[full observation](2.16/writes-20261227.md#relay-schedule-warning-on-this-unit)
and the [rules for the 16 slots](2.16/writes-20261227.md#sixteen-relay-slots).

### Linked blocks

| After writing | Read again | What is linked |
| --- | --- | --- |
| 12 | 14 and 65 | Signal limits and room delay with 14, L1 curve points and shift with 65 |
| 14 | 12 and 66 | Signal limits and room delay with 12, L2 curve points and shift with 66 |
| 65 | 12 and 66 | L1 curve points and shift with 12, the [shared curve mode](calculation-216.md#shared-curve-mode) with 66 |
| 66 | 14 and 65 | L2 curve points and shift with 14, the shared curve mode with 65 |

The curve points here are the ones at −20, 0 and +20 °C, offsets 1, 3 and 5.
[linked-bytes.csv](2.16/linked-bytes.csv) lists every pair of addresses. Ten of
the eleven links have been seen in both directions. For the L2 point at +20 °C
only the write to ID 14 is recorded as changing the other copy.
