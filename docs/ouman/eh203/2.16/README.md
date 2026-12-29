# Ouman EH-203 2.16 bench report

[EH-203 index](../README.md) · [29 December parameter and byte survey](survey-20261229.md) · [21 December transport follow-up](transport-20261221.md) · [22 December board test points](test-points-20261222.md) · [27 December clock and schedules](clock-schedules-20261227.md) · [Temperatures from the serial line](bus-measurements-20261227.md) · [Calculation details](../calculation-216.md) · [Tables](#data-dictionary)

On 18 December 2026 a single EH-203 identified itself as version **2.16**,
build **Sep 16 10**. The controller was on a bench with its outputs disconnected.
The Mac communicated over a USB serial adapter. We measured the calculation
reported by the controller, including how it changed after a setting was
edited and restored.

Two results matter when implementing a reader. **ID 15[14] and [26] are the
calculated L1 and L2 supply targets** on this unit. **A curve mode change on
either circuit affected both circuits**, with a delay before the intermediate
temperatures changed. The [calculation report](../calculation-216.md) gives
the evidence, including examples that distinguish two rounding rules.

**Later write tests extend this report.** On 27 December the remaining mapped
fields were changed one at a time on the same unit. Operating modes, relay 1
overrides, input roles and routing were tested separately. The
[write report](writes-20261227.md) has the results. Notes below that start with
*27 December* point to them.

All IDs and payload offsets below are decimal unless marked as hex. Offsets
start at zero after the two address bytes. Temperatures are in °C, except
where a raw value or scale is specified. DHW means domestic hot water.

**29 December follow-up.** [Four clock fields went backwards](followup-20261229.md#four-clock-fields-went-backwards)
and the [room input swap](room-20261229.md) left different corrections
on the two circuits even at zero room error. See the [pump indication](followup-20261229.md#pump-indication-within-a-minute)
and [reply status](status-20261229.md) for updated timing evidence.

## Coverage and restoration

| Series | Reads | Write attempts including restores | Negative replies | Total pairs | ID 15 samples |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline and individual settings, a00–f and z | 2,237 | 94 | 0 | 2,331 | 958 |
| Paired modes, overrides and L2 curves, g–h | 1,225 | 48 | 1 | 1,273 | 500 |
| Cross-circuit and rounding checks, i–k | 817 | 32 | 0 | 849 | 313 |
| **Total** | **4,279** | **174** | **1** | **4,453** | **1,771** |

The totals include complete logged exchanges only. A preliminary identification,
separate panel traffic and a failed exclusive port open with no requests are
outside these totals. Each of the 173 accepted writes matched the first two
subsequent reads of that block. Some values changed later.

* Each full comparison covered 71 distinct IDs with 1,253 bytes of payload.
  The checked settings were IDs 4–14, 16, 44, 47, 65 and 66. All 496 bytes
  matched at the end of each series. Only the time-like fields in IDs 2, 3,
  36 and 38 differed. Modes, calculation, routing, drive and override values
  matched their references.
* The first group comprised 47 change/restore pairs at 29 distinct byte
  locations in nine IDs. Of the 88 entries in the existing field map, 27
  were exercised in this group. Across the three groups 45 entries had
  at least one changed field with two matching readbacks. Some later curve
  writes changed several fields together. These counts establish storage
  behavior. Functional evidence is described separately below.
* Write verification was bounded to the matching unit. When the live panel
  held the port, the initial open failed without sending data. Monitoring
  was paused during exclusive tests and resumed after restoration.
* No power cycle, factory reset, firmware replacement or long-term persistence
  test was performed. The comparisons cannot establish the state of internal
  memory or restore a consumed event.

## Hardware and software boundary

The adapter identified as FT232R. The controller responded to native EIA-232
at **4,800 bit/s, 8N1, no flow control**. In the 31-byte ID 1 payload,
bytes 4–7 contain ASCII `203` and a zero terminator, byte 8 is `D8` hex
(216) and bytes 9–17 contain the build text. The device-specific prefix is
omitted. A serial adapter identifier cannot identify the controller CPU.

In the [manufacturer's later 2.18c manual, page 44](https://kauppa.ouman.fi/wp-content/uploads/2026/01/EH-203_ver.2.18c-_FIN_press.pdf#page=44)
a chip appears to carry the NEC logo. Counting the repeated lead positions on
the four edges of the photographed package suggests 30 + 30 + 20 + 20 = 100
pins. That photo is from a different manual revision. Its marking is incomplete
and the board was not inspected in the initial serial experiments.

Later [board photographs](i2c-20261222.md#what-the-board-showed) show
D78070AGF at N28. The [Renesas data sheet, section 7](https://www.renesas.com/en/document/dst/upd78070a-data-sheet#page=36)
specifies external ROM for this processor. The socketed N24 is marked
[AT27C020](https://www.microchip.com/en-us/product/at27c020), a 256 KiB
one-time programmable EPROM. This makes N24 a candidate for the program
store. Neither the wiring nor its contents or bank layout were verified.
The separate 24C08WP at N30 is a 1 KiB EEPROM. No bytes have been
reliably mapped in the [passive captures](status-20261229.md#additional-bus-capture).
The runtime environment and any firmware update path remain unknown.

The serial work established access to application data. No shell, filesystem,
boot log or controller executable was obtained. No matching public firmware
image was located in the sources checked. The Windows transport library
described below runs on the PC. Its machine code cannot identify the
controller OS. The Ouflex research guided how we captured and compared data. Its ARM/Linux,
file, library and RPC findings are specific to that family.

## Transport observations

The 4,453 replies accounted for 136,518 bytes after 31,510 request bytes.
4,331 replies arrived in multiple reads. The median time from the recorded
transmission to the last received chunk was 126.30 ms, the 95th percentile
155.11 ms and the range 31.69–469.65 ms. These include host and serial
delays. A read may return a fragment, a complete frame or a new portion
of a pending frame.

| Item | Observed format in hexadecimal |
| --- | --- |
| Read request | `02 81 02 00 ID SUM` |
| Read reply | `02 HH LEN 00 ID DATA SUM` |
| Example ID 18 request | `02 81 02 00 12 95` |
| Example with sensor fault | `02 06 04 00 12 86 5A FC` |
| Example positive acknowledgement for ID 12 | `02 06 02 00 0C 14` |
| Negative reply during ID 51 test | `02 05 02 00 FF 06` |

Total frame size was LEN + 4. SUM was the low byte of the sum from
the operation or status byte through the last address or data byte.
The observed write operation was `82` with the whole block. The test
decoder checks the response length and address as well as the checksum.
It rejects high-bit request echoes and bit-zero errors. The special
negative reply was counted separately. No live write API is added here.

Across all replies, status `06` appeared 4,369 times, `02` appeared 81 times,
`2E` appeared twice and `05` appeared once. The middle bits have incomplete
semantics. A nonzero status alone cannot identify an alarm.

### Event handling

ID 46 was read three times outside the 71-ID profile. Each reply held 29
data bytes. Only offsets 20 and 21 changed between the first two payloads,
consistent with time fields. The second and third payloads were identical.
The following sequence gives each ID in decimal and its status in hex.

```text
1/06   46/02   45/2E   46/02   45/02   46/02   45/02   1/02
```

ID 45 stayed at `FE07` in that run. All 75 replies in the next full comparison
used status `02`. The next series began with `2E` on ID 1 and resumed `06`.
The sequence leaves open whether reading ID 46 advances a queue or marks a
message received. No explicit alarm acknowledgement was sent. ID 46 was
excluded from the follow-up tests.

### PC-side evidence

The Ouman Trend 2.10 configuration used a 4,800 bit/s direct connection
and a 1,500 ms timeout. A local export inspection of OMSER.DLL identified
`OMS_Read` at 0x4023D4 and `OMS_Write` at 0x402354. In this DLL copy,
0x40241D called 0x402994. Disassembly showed the start byte check at
0x402A33, length plus four at 0x402A4C, the two address bytes accounted
for at 0x402AAB, the additive checksum at 0x402B25 and 0x402B3D, and
the status bit-zero check at 0x402B50. Addresses are specific to this
PC library. Export inspection and LLVM disassembly supplied this evidence.
The attempted Hopper analysis timed out. The [2.18 transport notes](../../EH203_RS232.md#rea-evidence)
describe corroborating PC-side evidence.

## Settings and control logic

### Heating circuits

The [manufacturer's guide, pages 5–10](https://ouman.fi/documentbank/EH-203__manual__fi.pdf#page=5)
describes the 0 °C fallback when outdoor sensing is unavailable. The
curves were moved around this fixed fallback. No real outdoor temperature
sweep took place.

| Baseline quantity | L1 | L2 |
| --- | ---: | ---: |
| Supply at −20 / 0 / +20 °C | 73 / 47 / 19 | 62 / 42 / 20 |
| Ordinary minimum / maximum | 21 / 70 | 15 / 70 |
| Room setting | 21.5 | 21.5 |
| Drying contribution | +3 | +2 |
| Parallel shift | +3 | 0 |
| Observed return contribution | +20 | No confirmed term |
| Upper-limit contribution | −3 | 0 |
| Calculated target | **70** | **44** |

In three-point operation ID 65 or 66 holds the curve. Byte 0 of each
was 1. Bytes 1, 3 and 5 correspond to the principal temperatures. For
five-point operation byte 0 became 0, bytes 2 and 4 supplied the additional
temperatures and bytes 6–8 were the signed inner outdoor coordinates.
Changing X3 to +5 in three-point mode left L2 at curve 42 and target 44.
The mode change replaced intermediate temperatures in both circuits.
See [interpolation and timing](../calculation-216.md#shared-curve-mode).

* A change to ID 65[3] appeared in ID 12[1] and ID 66[3] in ID 14[1].
  The L1 warm point appeared at ID 12[2] and the L2 cold point at ID 14[0].
  Each circuit's shift also appeared at offset 9 in its curve block.
  A one-byte change in the possible L1 name at ID 65[10] was read back
  and restored. The characters and site label are withheld.
* *27 December:* these links work in both directions. A write to ID 12[0–2] or
  ID 14[0–2] changed the curve block, and a write to offset 9 of a curve block
  changed the shift. The signal limits and the room delay are linked between
  ID 12 and ID 14 in the same way. See [linked-bytes.csv](linked-bytes.csv).
* ID 12[10] values 5, 6, 7 and 10 yielded return contributions of
  20, 24, 28 and 40 at ID 15[11]. Changes to the cold-end return
  minimum and the return maximum had no observed effect here. The factor
  of four was observed with the return sensor fault present.
* The three-point estimate used the centre point plus drying and shift,
  plus four times that return setting for L1, then applied the ordinary
  per-circuit bounds. It agreed on both targets in 32/32 final samples
  from the automatic-mode subset of c and d. This includes changes that
  did not affect either target. These data were used to fit the model.
* In those trials, first observed target changes fell about 2.79–9.10 s
  after transmission. This is a polling interval observation. An early
  L2 maximum trial in b ended with the setting restored twice but the
  calculation still stale. Later series verified it with a longer window.
  The shift mirror could update before the target.
* Across all three groups, 1,474 of 1,771 ID 15 samples had both targets
  equal to the sum of the mapped terms. The 297 other samples include
  standby, transitional readings and rounded contributions. One c/L1dry
  sample contained 70 in unmapped byte 16. Its function is unresolved.

### Night reduction and standby

ID 42 byte 1 held the L1 mode in the low nibble and L2 in the high nibble.
Baseline was `00 00`. The table lists settled observations. Restoration
was checked after nested changes in reverse order.

| Test | L1 / L2 target | Evidence |
| --- | --- | --- |
| Single-circuit standby | 10 / 44 or 70 / 10 | Mode 3 overrides ordinary minima |
| Both in standby | 10 / 10 | ID 42 = `00 33` |
| Change L1 zero-degree standby minimum | 14 / 10 | ID 12[8] set to 14 |
| Separate L2 zero-degree test | 10 / 7 | ID 14[7] set to 7 |
| Separate cold-end settings | 10 / 10 | ID 12[9] and ID 14[8] individually changed 30 → 40 |
| Night mode, zero reduction | 70 / 44 | Mode 2 on either circuit |
| L1 night reduction 5 | 68 / 44 | ID 15[4] = −5 and [9] = 0 |
| L2 night reduction 5 | 70 / 39 | ID 15[19] = −5 |
| L1 night reduction 10 | 63 / 44 | 73 − 10 before limiting |
| Same with L1 minimum 67 | 67 / 44 | ID 15[10] = +4, then 0 on restoration |

L2's upper bound 43 contributed −1 at ID 15[23]. A lower bound of 46
contributed +2 at [24]. Increasing L1's high limit from 70 to 80
allowed the unbounded value 73. A negative signed byte such as `FD`
represents −3. The lower-limit experiments confirm the order of the
night reduction and the ordinary supply bounds on this unit.

### Sensors, digital inputs and outputs

Seven of the eleven Trend analogue points returned `865A` at baseline.
These were IDs 18, 20, 23, 24, 25, 26 and 41, corresponding to outdoor,
L1 supply, L1 return, DHW supply, DHW circulation, L2 supply and T11.
IDs 21, 27, 33 and 34 returned zero. Enabled routing and physical validity
of those zeros remain unverified. ID 17 partially describes routing.
The actual purpose of T6 remains open. The fault marker cannot distinguish
a missing sensor from a failed one.

| Observation | Interpretation and limitation |
| --- | --- |
| ID 45 = `FE07` | Low masks 1, 2 and 4 set. Both relay masks 8 and 16 clear. Input polarity was not measured. |
| Relay 1 function 5, relay 2 function 0 | Consistent with heating pump and unused relay respectively. Pump summer threshold 22 → 23 was read back. |
| ID 44[9] temporarily 1, empty schedule | ID 59[2] = `10` produced `FE17`. The value was `FE07` at `20` and at automatic `00`. Only bit 4 changed. Both override and configuration were restored. |
| IDs 49 and 50 = 0 | Motor-type codes at ID 12[21] and ID 14[17] were 0. Treat as three-state drives. These bytes cannot establish an opening percentage. |
| ID 51 = 30 | Candidate DHW command percentage. No independent position feedback was available. A DHW target change from 54 to 55 did not change it. |
| ID 42 = `05 00` | Accepted in the DHW manual-mode trial. A direct ID 51 change from 30 to 35 was rejected. Five later reads in that run remained 30. The reason remains open. |

The tests establish reported digital states and software commands.
Relay contacts, valve travel and physical motor direction were not measured.

*27 December:* ID 42 also accepted codes 1, 4 and 5 for both circuits and 4, 6
and 7 for DHW. ID 58 took the same relay 1 override codes as ID 59 takes for
relay 2. ID 45 stayed at `FE07`, with relay 1 unused. Input roles in ID 43 and
four routing bytes in ID 17 could be changed and restored. See the
[control and input tests](writes-20261227.md#additional-control-and-input-tests).
Code `0B` in ID 17 makes the controller take a measurement [from the serial
line](bus-measurements-20261227.md). With the outdoor temperature given that way and
relay 1 as the heating pump, the [summer stop](bus-measurements-20261227.md#summer-stop-of-the-pump)
could be seen in ID 45.

### Tuning and metering

Both heating circuits reported a P band of 140 °C, I time of 50 s,
D time of 0.0 s and actuator travel time of 150 s. DHW showed 65 °C,
18 s and 0.0 s, with feed-forward 140 °C and fast drive 60%. L1 P,
L2 I, DHW D, feed-forward and fast drive changes were read back and
restored. No working sensor loop, flow variation or actuator feedback was
available to determine the dynamic control law. See the [manufacturer's
tuning description](https://ouman.fi/documentbank/EH-203__manual__fi.pdf#page=22).

The proposed pressure range was 8.0 bar. The high threshold was changed
from 2.2 to 2.3 bar and restored. There was no pressure stimulus. IDs
60, 61, 63 and 64 match proposed district heating meter fields. The
pulse sources, scaling and units were not independently confirmed. The
values must not be used as verified consumption or billing data.

### Clock and schedule

IDs 2 and 3 first returned `07 D0 8C 78 8D 54 0B`. Applying the 2.18
year/month/day/hour/minute/second layout would give month 140 and minute
84. The seconds advanced and other bytes carried over. Later comparisons
also showed changes at offsets 3–6 and in the suffixes of IDs 36 and 38.
The recorded host times were used for elapsed intervals. The controller
clock was left unchanged and the battery was not tested.

IDs 4–11 were zero-filled at baseline. The time and weekday/function
pairings in the block list were candidates, and no schedule was seen to
run in these tests. The [22 December follow-up](followup-20261222.md#clock)
explains the clock anomaly.

*27 December:* the clock was set through ID 2, and schedules written to IDs 4–11
were carried out, except the end of a DHW boost. The weekday is a separate counter
in ID 40. See [clock, weekday and schedules](clock-schedules-20261227.md). The four
relay blocks kept 16 events. See [the relay
slots](writes-20261227.md#sixteen-relay-slots).

## Firmware comparison and open questions

The 2.16 unit had the same regular 71-ID length distribution as the
earlier 2.18 unit. The earlier 17-ID snapshot showed five-point curves.
The 2.16 baseline used three points. That difference can arise from
configuration. The 2.18 candidate target offsets and 2.15 reference
mapping helped choose the experiments. This evidence does not establish
identical write semantics across firmware revisions.

A legible chip marking or matching vendor image would help identify the
processor and runtime. Healthy sensor inputs and independent output
measurements would be needed to evaluate return compensation, PID
dynamics, actual valve position, feedback, schedule execution and alarm
behavior under normal operating conditions. Neither the physical LCD nor
other units were compared with the calculated target bytes in this run. The
[22 December follow-up](followup-20261222.md#display-comparison) adds an LCD
comparison for this unit.

## Data dictionary

These tables are derived observations, with elapsed times in seconds or
milliseconds as indicated. They omit site labels, unit identifiers, raw
device backups and vendor files. A blank timing cell means the transition
was outside the sampling window or was never observed. A blank field
reference means the corresponding test or mapping was unavailable.

| File | How to use it |
| --- | --- |
| [sessions.csv](sessions.csv) | 25 logged runs. Counts, byte totals, status distribution, fragmentation and response times. Write attempts include restoration. |
| [blocks.csv](blocks.csv) | 71 regular IDs, payload lengths, candidate roles and traffic counts across all runs. Roles include the 22 and 27 December results. Add the three exceptional reads of ID 46 to reconcile the read total. ID 48 was outside the profile. |
| [fields-observed.csv](fields-observed.csv) | 88 initial values in engineering units plus the trial names where the field changed and matched two reads. Join to [fields.csv](../fields.csv) by key for type, scale and source. An enum value is a raw code. |
| [trend-comparison.csv](trend-comparison.csv) | 26 English labels aligned with the Trend definitions. The end offset is inclusive. A zero mask denotes a scalar. The Modbus reference belongs to a separate interface. |
| [trials.csv](trials.csv) | 47 individual changes. Old and new are decimal bytes, including for changes to one byte of a wider field. L1_extra is the observed return term. The restore-window flag concerns ID 15. The final column concerns the changed block. |
| [three-point.csv](three-point.csv) | 32 fitted automatic-mode predictions and final observations. See the trial name for the corresponding change. |
| [windows.csv](windows.csv) | 31 settled g/h windows, including controls. L1 and L2 are targets. The optional digital, drive and override columns use hexadecimal. stable3 compares the final three ID 15 payloads. |
| [validation.csv](validation.csv) | 24 new five-point observations and two centre controls. Includes complete numeric curve coordinates, exact fractions, predicted values, final targets, correction terms and sample timing. |
| [transitions.csv](transitions.csv) | 13 paired windows of 21 samples each, including the final control. Counts distinguish both old, one circuit updated, and both updated. The pairs refer to curve contributions. |
| [calculation-states.csv](calculation-states.csv) | All 1,771 ID 15 observations summarized in 283 consecutive runs. Grouped within each series, case and phase by equal payload. Use count as the weight. Times are relative to the first request of the series. Residual means target minus the mapped terms. |

Two more tables come from the 27 December write tests.

| File | How to use it |
| --- | --- |
| [write-coverage-20261227.csv](write-coverage-20261227.csv) | 88 rows in the order of [fields.csv](../fields.csv), with the earlier evidence and the one-byte trial of 27 December. The [write report](writes-20261227.md#coverage-of-the-88-named-fields) explains the columns. |
| [linked-bytes.csv](linked-bytes.csv) | 11 settings stored in two blocks. `id` and `offset` match fields.csv. `field_to_other` and `other_to_field` give the date when a write in that direction was seen to change the other copy. Blank means that no such observation is recorded here. |

The [small interpolation fixture](../../../../tests/fixtures/ouman_eh203/curves_216.csv)
contains the active line segments for the 14 earlier and 24 validation cases.
The coordinates are outdoor temperature X and supply temperature Y in °C.
The case names match the corresponding tables.

### Reading the series

| Label | Purpose |
| --- | --- |
| a00–a13 | Baseline snapshots, with full comparisons at a00, a07 and a13 |
| b | Early short observation windows, including the delayed L2 maximum |
| c and d | Extended calculation, tuning, setting and mode tests |
| e | Night reduction with the circuit held in night mode |
| f and z | Exceptional ID 46 sequence and final full comparison |
| g | Shared mode, standby, limits, relay 2 and the rejected DHW drive request |
| h | L2 interpolation with two centre controls |
| i | Fresh full reference check |
| j | L1-initiated switch stopped when intermediate temperatures had not yet settled. Both curves were restored. |
| k | L1-initiated repeat after three matching curve pairs, 12 paired tests and a centre control |

In validation.csv, `whole` rounds the line directly. `tenths` rounds to the
nearest tenth first. `upper_tenth` and `lower_tenth` use the next higher
or lower tenth, with exact tenths unchanged. `hundredths` rounds to two
decimals first. All then round to whole degrees with halves up. The five
models matched 8, 16, 24, 8 and 8 of the 24 validation samples respectively.
The matched upper-tenth model gave 12/12 on each circuit. The segment counts
from the cold end were 2, 10, 10 and 2. Predictions were saved locally
before running the validation series.

The `target_given_base` and `correction_given_base` columns use the rounded
reported curve byte. They matched 24/24 targets and 18/24 upper-limit
corrections. The subsequent `high_from_tenths` interpretation matched all
24 corrections. It is an explanation fitted after observing the discrepancy.
The timing columns measure from the corresponding circuit's write request
to the last differing sample and the first sample in the final run.
Sample times delimit the interval in which the change was observed.

### Reproduce the public checks

From the repository root with the development dependencies installed, run

```sh
python -m pytest -q tests/test_eh203_calculation_216.py tests/test_eh203_evidence_216.py tests/test_eh203_write_evidence_216.py tests/test_eh203_followup_216.py
```

The tests use the published tables and synthetic frames. No adapter is needed.
The public tables enable checks of the models and aggregate counts. Independent
revalidation of raw frame checksums requires the private captures.

## Sources and attribution

* Original bench measurements on the controller identified above.
* [Ouman EH-203 operating manual](https://ouman.fi/documentbank/EH-203__manual__fi.pdf)
  for fallback behavior, controls and configuration. [Curve selection, page 34](https://ouman.fi/documentbank/EH-203__manual__fi.pdf#page=34)
  describes the three-point and five-point options.
* [Ouman Trend](https://ouman.fi/ouman-sovellukset/) for comparison with the
  2.10 EH-203 field metadata and local transport library. Vendor files are
  excluded.
* [EH-203 Manager registry](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/src/ouman_eh203/registry.py)
  and [2.15 experiments](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/docs/PARAMETER_MAP.md)
  for prior field definitions and candidate interpretations. The repository's
  [MIT notice](../NOTICE.txt) covers the imported registry definitions.
