# EH-203 2.16 • supply calculation on the native serial link

One bench controller reported 2.16 and build text `Sep 16 10`. Outputs were
disconnected. Outdoor, supply and return readings included the fault marker
`86 5A`. These results describe the controller's calculated targets under
those conditions. Later the [outdoor and room temperatures were given over the
serial line](2.16/bus-measurements-20261227.md), which showed the [curves at other
outdoor temperatures](#curves-at-other-outdoor-temperatures). Operation with real
sensors, the PID loop and other builds remain unverified.

[EH-203 research index](README.md) · [Full bench report and data](2.16/README.md) · [Native serial framing](../EH203_RS232.md) · [Offline decoder](../../../tools/eh203_calculation_216.py) · [Synthetic test cases](../../../tests/test_eh203_calculation_216.py)

## Read the calculation

Pass complete native replies from the same settled interval. The decoder
checks the frame, status, checksum, expected length, ID and build. It opens
no port and changes no live profiles.

```python
from tools.eh203_calculation_216 import decode

result = decode(identity_reply, calculation_reply, modes_reply, digital_reply)
print(result["L1"]["target_c"], result["L2"]["quality"])
```

All offsets are zero-based in the ID 15 payload. Corrections are signed
bytes in whole degrees Celsius. Blank entries have no confirmed mapping.
The room compensation and the outdoor delay were added on 27 December.

| Term | L1 | L2 |
| --- | ---: | ---: |
| Curve contribution | 0 | 15 |
| Room compensation | 1 | 16 |
| Night reduction | 4 | 19 |
| Autumn drying | 6 | 21 |
| Outdoor delay | 7 | 22 |
| High limit correction | 9 | 23 |
| Low limit correction | 10 | 24 |
| Return effect | 11 | |
| Parallel shift | 13 | 25 |
| Calculated target | 14 | 26 |

The manual lists the parts of the supply temperature in the same order
([page 10](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=10)). By that
order offsets 2, 3, 5, 8 and 12 would be the E-compensation, the S-compensation, the
pre-increase, the half-speed exhaust fan and the district heating output limit of
L1. They were always 0 here, so this is a candidate reading only.

**Use the target bytes even when no limit is active.** In the
[29 December room experiment](2.16/room-20261229.md), 41 successive L2
replies had a curve of 42 °C, a room term of −5 °C and a target of
38 °C. All other terms were zero. The sum of the signed terms can differ
from the reported target.

**Offset 15 followed L2's curve** even with the L1 target held at 70.
For example, reducing the L2 centre point from 42 to 37 changed offset
15 to 37 and offset 26 to 39. The Trend mapping of this byte to the L1
setpoint disagrees with that observation on this build.

* L1 started at 47 + 3 + 3 + 20 = 73 °C. Its high limit contributed −3.
  A night reduction of 10 gave 63 °C. Raising the minimum to 67 made
  offset 10 equal +4 and the target 67. Restoring the minimum gave 63.
* In ID 42 byte 1 the low nibble selects L1 and the high nibble selects L2.
  Observed codes include 0 for automatic, 2 for night and 3 for standby.
  With both in standby the targets were 10/10. Independent changes to
  ID 12[8] and ID 14[7] gave 14/10 and 10/7, respectively.
* ID 45 changed from `FE 07` to `FE 17` during relay 2 override. Bit 4
  represents the reported state. Physical contact closure was not measured.
* An attempted change of ID 51 from 30 to 35 in electrical manual mode
  returned a negative reply. Subsequent reads stayed at 30.
* Readbacks can precede the target update. Check both the terms and the
  operating mode. Standby can override the ordinary sum. The decoder
  preserves nonzero unmapped offsets and reports any difference.

## Shared curve mode

Changing byte 0 from 1 to 0 selected five-point operation. The other
circuit followed in both directions, whether the change started in ID 65
or 66. The two intermediate temperatures changed later. They agreed
with adjacent endpoint averages in these examples.

| Circuit | Three principal temperatures | Intermediate pair before | Pair after |
| --- | --- | --- | --- |
| L1 | 73, 47, 19 | 50, 28 | 60, 33 |
| L2 | 62, 42, 20 | 51, 31 | 52, 31 |

In the L1-initiated test the old intermediate values were still visible
about 7.8 seconds after sending the change. They had changed by the next
check at 11.6 seconds. Restoring the original mode left intermediate
values in the other block changed. Both blocks were restored and checked.
A single successful readback cannot establish that the pair has settled.

In an earlier L2 series, moving the inner points around the 0 °C fallback
gave 14 observations. Rounding the linear value to the nearest tenth and
then to whole degrees with halves up fitted 14/14. Direct rounding to
whole degrees fitted 13/14. The discriminating case used (−7, 42) and
(+10, 31). The linear value 37.4706 gave a displayed calculation byte of
38 and a target of 40. Other arithmetic can also fit this sample.

## Testing the rounding rule on both circuits

The first 14 L2 measurements could not distinguish two candidate rules.
I saved predictions for 12 additional pairs of curves before sending them
to the controller. Each pair used different L1 and L2 curves. Moving the
three interior X coordinates placed the fallback 0 °C on each of the
four segments, including the two outer ones. Neither the initial mode
switch nor the final centre-point control is counted in the 24 new results.

| Linear interpolation followed by | Initial L2 | New L1 and L2 |
| --- | ---: | ---: |
| Nearest integer | 13/14 | 8/24 |
| Nearest tenth, then nearest integer | 14/14 | 16/24 |
| Round up to a tenth, then nearest integer | 14/14 | 24/24 |

Ties round up in this comparison. With points (−6, 47) and (9, 33),
the exact value 41.4 gave 41. With (−6, 47) and (11, 34), the value
42.41176… gave 43. The nearest-tenth model predicts 42 in that case.
On the other circuit 43.41176… gave 44.

For a decreasing segment spanning zero, an equivalent integer calculation
truncates the temperature **drop** to tenths before subtracting it from
the colder endpoint. The offline helper `estimate_at_zero` implements this
candidate model. It uses no measured target bytes. Agreement at these
points does not establish a unique algorithm or behavior with valid sensors.

```python
from tools.eh203_calculation_216 import estimate_at_zero

assert estimate_at_zero((-6, 47), (9, 33)) == 41
assert estimate_at_zero((-6, 47), (11, 34)) == 43
```

[Measured segment pairs](../../../tests/fixtures/ouman_eh203/curves_216.csv)
contain the case labels, the two active points and the final reported curve byte per
observation. Each new pair had 21 calculation samples. Both curve blocks
were checked before and after each window. The last three complete ID 15
payloads agreed within each window.

**Timing matters.** In case `g4286` the first nine samples still held
the previous pair. In `e4444` the two writes were about 1.21 s apart.
The first two calculation replies contained the new L1 term and the old
L2 term (44, 40). The next reply gave (44, 47). For multi-block changes,
check each affected term against the requested state and allow the
calculation to catch up. Repeated identical reads alone can be stale.

### Why the rounded terms can disagree

The calculated targets agreed in all 24 cases with the predicted curve
term plus 26 on L1 or 2 on L2, capped at 70 °C. These additions reflect
the specific bench conditions. In all six new L1 cases with a negative
high-limit term, the reported correction was one degree closer to zero
than the value inferred from the rounded curve byte. For example, a
linear value of 49.45 produced a curve term of 50, correction −5 and
target 70. The other contributions totalled 26, so the reported terms
sum to 71. The final three readings were identical.

One explanation consistent with the data is that the controller retains
tenths through limiting and truncates the signed correction toward zero
for reporting. This would give 49.5 + 26 = 75.5 and a reported −5 from
−5.5. Treat the ID 15 target as authoritative for this calculation, and
preserve the residual even after the terms settle.

## Curves at other outdoor temperatures

Until 27 December the unit had no outdoor temperature and used 0 °C. Then the
outdoor temperature was [written over the serial
line](2.16/bus-measurements-20261227.md) from −40 to +35 °C. Both circuits had
three points at −20, 0 and +20 °C: 75, 45 and 25 °C on L1, and 84, 42 and 20 °C on
L2. There were no other corrections. The supply limits were 15 and 70 °C.

| Outdoor °C | L1 curve term | L1 target | L2 curve term | L2 target |
| ---: | ---: | ---: | ---: | ---: |
| −40 | 105 | 70 | 126 | 70 |
| −30 | 90 | 70 | 105 | 70 |
| −20 | 75 | 70 | 84 | 70 |
| −13.7 | 66 | 66 | 71 | 70 |
| −10 | 60 | 60 | 63 | 63 |
| −4.5 | 53 | 53 | 53 | 53 |
| 0 | 45 | 45 | 42 | 42 |
| 5 | 40 | 40 | 37 | 37 |
| 10 | 35 | 35 | 31 | 31 |
| 20 | 25 | 25 | 20 | 20 |
| 35 | 10 | 15 | 4 | 15 |

* **The outdoor temperature is rounded to a whole degree first**, halves away from
  zero. −4.5 °C gave the same terms as −5 °C, and 19.5 °C the same as 20 °C.
* **The curve does not end at its outer points.** It goes on in a straight line
  below −20 °C and above +20 °C. At −40 °C the L2 curve asked for 126 °C, and only
  the maximum supply temperature kept the target at 70 °C.
* **The limits work on tenths**, as proposed above. At −25 °C the L1 curve gives
  82.5 °C. The curve term was 83, the correction −12 and the target 70.

`estimate_curve` in the offline decoder calculates the curve term for any outdoor
temperature. It gives all 38 measured terms and the 38 terms of the earlier tests
at 0 °C.

```python
from tools.eh203_calculation_216 import estimate_curve

points = [(-20, 84), (0, 42), (20, 20)]     # three-point curve: points 1, 3 and 5
assert estimate_curve(points, -13.7) == 71
assert estimate_curve(points, -40) == 126   # before the supply limits
```

The [measured terms](../../../tests/fixtures/ouman_eh203/outdoor_216.csv) are part of
the tests.

## Scope and sources

The first two series comprised 3,604 request/reply pairs. The final
71-block comparisons matched all 496 bytes of the 16 known settings
blocks. The only differences were time-like fields in IDs 2, 3, 36 and 38.
The third series added 849 pairs and passed the same final comparison.
The [full report](2.16/README.md) covers all 4,453 exchanges.

The observations come from local bench measurements. The
[manufacturer manual, pages 5 and 34](https://ouman.fi/documentbank/EH-203__manual__fi.pdf#page=5)
describes the fallback outdoor temperature and curve types. Prior field
names and attribution are in the [field map](fields.csv) and
[notice](NOTICE.txt). Raw captures, full settings blocks, device identifiers
and vendor files are excluded.
