# EH-203 alarm handling over native RS-232

**Experimental, read only.** A sensor fault marker and a PC message indication
are observable separately. Neither proves that an alarm is currently displayed.
Do not poll ID 46. Reading it may advance a queue. No acknowledgement,
queue reader, alarm history or replacement for independent alarm monitoring
is provided.

## Evidence and scope

IDs and zero-based payload offsets are decimal. Byte values and virtual
addresses are hexadecimal. This study replayed existing records offline.
No new connection, write, key press, sensor change or event request was made.
The one exception is the [live test of 27 December](#live-test-of-27-december).

| Evidence | Source and what can be checked |
| --- | --- |
| B216 | Isolated EH-203 2.16, build Sep 16 10, RS-232, 18 Dec 2026. Reassembled RX fragments per TX in 26 private logs covering three series. Checked STX, length and SUM8 for 4,453 exchanges. [Counts by request ID and command](status-counts.csv) contain no payloads. [Bench report](2.16/README.md). |
| B218 | [Published redacted 2.18 sample](../../../tests/fixtures/ouman_eh203/physical_218.json), build Oct 29 12. ID 46 excluded. [Original report](../EH203_RS232.md). |
| P210 | [Ouman Trend](https://ouman.fi/ouman-sovellukset/) 2.10, Windows PE files inspected offline. REA identifiers below establish the artifacts or refer to the prior report. Address ranges independently checked with LLVM objdump. |
| M | [EH-203 Finnish manual](https://ouman.fi/documentbank/EH-203__manual__fi.pdf), printed pp. 9–10, 18–19 and 30–33. Functions and defaults can vary by revision and installation. |

### P210 static evidence

| Component and evidence ID | Observed operation |
| --- | --- |
| OMSER.DLL, REA exports `ev_1b7a245ccc110bbd9fdc8056a37eaa2f6ecf83a8fc5142cedff1fa18a451c1b3`, prior `ev_6a744005` | OMS_Read at 4023D4 calls 402994 at 40241D. 402A97–402AA1 copies frame byte 1 to an output. 40242E–402434 passes that low byte to the caller. 402B25/402B3D sum and compare, 402B50 tests bit 0 for error. |
| ConnectionServer.exe, REA image identity `ev_8d3f824e6f2e6da0f8f659361e8f88be3725691ebabea5adc1248c84530960da`, prior `ev_7d0f9b0b`, `ev_ea82fe70`, `ev_1d4b5a02` | 401FA8 read wrapper uses command 81 at 401FB0 and calls the read thunk at 401FED. A separate payload path uses 82 at 40204D. |
| ConnectionServer.exe, prior `ev_c1accae3`, `ev_04cd98c5` | 401FFE–402016 and 40209D–4020B5 test `(HH & 0x38) == 0x20` on successful replies. A match sets a byte at 418B4C indexed by the high address byte. 415D70 contains “VIESTI TULOSSA”. |
| Same executable, PC latch | 401B29 tests the cached flag. A set flag is cleared at 401B37 and reported. Otherwise 401B5A combines the node with 2D (ID 45), 401B5F calls 401FA8, 401B86–401B97 copies and clears the PC flag on success. |

This path can return a cached hint without another ID 45 transaction. Clearing
PC memory establishes nothing about the controller queue. The examined path
does not establish an automatic ID 46 fetch or a serial acknowledgement.
The second mask test occurs on a general payload path and does not identify
an acknowledgement command. Trend's EH-203.xml describes measurements.
The inspected Trend client strings and metadata did not establish an alarm
name table or a separate reader in Ounet. No controller firmware was examined.

## B216 status and event sequence

| Command | HH 02 | HH 05 | HH 06 | HH 2E |
| --- | ---: | ---: | ---: | ---: |
| 81 historical reads | 81 | 0 | 4196 | 2 |
| 82 historical changes and restorations | 0 | 1 | 173 | 0 |

05 was a rejection during the historical ID 51 attempt. Both 06 and 02
occurred on successful reads. Bit 2 alone is unclassified. The two 2E
statuses occurred on IDs 45 and 1. **2E & 38 = 28**, so neither matched.
There were zero matches across B216. In B218, ID 18 returned 22 (match)
and ID 45 returned 02 (no match). This rules out restricting the PC test
to ID 45. A changing status pattern can also match by coincidence.

In acquisition order the private event window was:

| Request ID | 1 | 46 | 45 | 46 | 45 | 46 | 45 | 1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HH | 06 | 02 | 2E | 02 | 02 | 02 | 02 | 02 |

ID 45 data stayed FE07 throughout that window. Across all series it was
FE07 in 65 reads and FE17 in eight (relay 2 mask 10). All 75 replies
in the following full pass were 02. This temporal association cannot
distinguish queue movement, message receipt, a clock update or coincidence.
No synchronized healthy / fault / cleared transition was available.

### ID 46 candidate layout

Three previously recorded 35-byte replies had LEN 1F, address 00 2E
and 29 bytes of data. Only offsets 20 and 21 changed. Samples two and
three were equal. No raw frame is distributed.

| Offset | Observation | Interpretation |
| --- | --- | --- |
| 0–15 | Only 7 and 8 were nonzero (74 and 64). | No direct measurement index 1–11. The adjacent BE word 7464 is 29796, outside the expected temperature range at both scales. No confirmed text or value field. |
| 16–17 | 07 D0, also found at the start of IDs 2 and 3. | BE year candidate 2000. The only possible direct one-byte index anywhere is the overlapping 07. No evidence that it means DHW. |
| 18–19 | 8C 78 | Invalid ordinary month/day. |
| 20–21 | 8C 76 became 8D 7D | Changing time-like pair. Invalid ordinary hour/minute. |
| 22 | 1F | Possible seconds (31). |
| 23–28 | Zero throughout | Unknown. |

Following the event window, ID 2 and ID 3 shared the same first six bytes
as the later clock candidate, ending in 24 and 25 respectively. This is
consistent with five and six seconds of progression. Neither a packed
calendar nor a valid wall time is established. An unset or damaged clock
is possible. No 865A pair occurs in any record despite multiple faulty
inputs. No measurement index, signed value, event type or name is proven.

`ouman_native.eh203_alarms.record46(frame)` accepts one complete archived
reply only. It validates framing, status, address, length and SUM8, keeps the
seven clock bytes and returns a date only if the existing clock parser accepts
it. Outside that window it enumerates index candidates and overlapping signed
BE words at /10 and /100. The 865A sentinel suppresses both scales. Candidates
are hypotheses, including zeros. Do not select one just because it looks plausible.

### Live test of 27 December

One isolated 2.16 controller without sensors or loads, after its
[clock had been set](2.16/clock-schedules-20261227.md#setting-the-clock).

* **The event now has the right time.** The one that was waiting had an invalid
  time. The next was stamped 27 December 2026, 18:29:14, and read three seconds
  later.
* **It still came every 302 to 303 seconds**, always with the code `66 64`, until
  the test ended at 19:00.
* **Input routing did not change it.** ID 17 pointed one measurement at a time to
  an input without a sensor for 5 to 6 minutes: L1 supply to input 2 and then to 5,
  L2 supply to 5, DHW supply to 7 and outdoor to 1. No other code came. The
  temperatures, targets, digital status and IDs 53, 56 and 96–101 stayed the same.

The manual suggests why it repeats. The last alarm stays until somebody
acknowledges it, even when its cause is gone. If the first phone does not
acknowledge an alarm message, it is sent again after five minutes
([page 18](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=18)). ID 46
would then be the alarm message for a phone or a PC, and `66 64` an old alarm that
nobody has acknowledged. This is an inference. No key was pressed and nothing was
acknowledged in this test.

The test does not show what byte 8 means. Sensor alarms are taken into use by the
start function on the keypad
([page 17](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=17)), so a
route alone may not raise one.

## Source mapping

M and Trend map measurement numbers to native read IDs as follows. A route
can be disabled or reassigned. The table describes observations available
to research, not a list of new polling requests.

| Measurement | Native ID | Typical role |
| --- | ---: | --- |
| 1 | 18 | Outdoor |
| 2 | 20 | L1 supply |
| 3 | 21 | L1 room |
| 4 | 23 | L1 return |
| 5 | 26 | L2 supply |
| 6 | 27 | Free / pressure |
| 7 | 24 | DHW supply |
| 8 | 25 | DHW circulation |
| 9 | 33 | L2 return / free |
| 10 | 34 | Free / burner |
| 11 | 41 | Free / relay |

Configuration offsets below come from the [prior field map](fields.csv)
and its [notice](NOTICE.txt). They are separate from active alarm states.

| Alarm in manual | Native evidence and limits |
| --- | --- |
| Sensor error | 865A at [0:2] on IDs 18, 20, 23, 24, 25, 26 and 41 in the initial B216 sample. An optional zero may mean an unused input. |
| Freeze risk | Supply and return readings are potential inputs. No confirmed activation bit or timer. |
| DHW high | ID 24 supply. ID 16[6] candidate threshold was 75 °C on this unit, distinct from the 65 °C manual default. |
| Network pressure | M6 when configured. ID 47[1–3] had decimal 22, 7, 5 matching 2.2, 0.7 and 0.5 bar high/fill/low defaults. Manual p. 30 specifies 60 s. No pressure conversion or alarm bit verified. |
| Leakage and continuous consumption | Meter pulses or configured contacts. ID 47[4] consumption interval candidate was zero. No leak event observed. |
| Supply deviation | IDs 20/26 versus ID 15[14]/[26]. IDs 12[26] and 14[22] were 25. ID 44[28] was 6 in ten-minute units, consistent with the 60 min default. |
| External alarms | M6/9/10/11 and Dig1–3 depend on role and contact polarity. ID 45 BE masks 01, 02, 04 are raw input levels. Both NO and NC are possible. No direct alarm mapping. |

B216 mode trials changed the two nibbles of ID 42[1] for L1/L2 operating
modes. ID 43 remained 0000 in baseline captures. Neither supports a verified
NO/NC map. The manual's text editor permits naming alarms. A targeted search
for manual example names in the existing initial capture (CP1252, UTF-8,
UTF-16LE) yielded no verified text location. No unknown block was decoded.

A panel key silences the buzzer and an unresolved fault can reappear after
20 seconds without a key press. MODBUS-200 can automatically acknowledge
locally ([manual p. 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7)).
These behaviors do not establish native serial acknowledgement semantics.

## Home Assistant and validation

The native profile retains the five existing fault markers (IDs 18, 20, 26,
24 and 25). The experimental diagnostic binary sensor `message_hint` means
that at least one successful response in the current snapshot passed the
PC mask test. It is not latched. Off only means no match. Missing coverage
without a match is unknown. A failed poll follows normal availability rules.
Do not rely on this diagnostic for protection or alarm delivery.

Run `python -m pytest -q tests/test_eh203_alarms.py` without hardware.
Tests use synthetic records and the existing B218 fixture. Native reader,
panel and capture sets still exclude 46. To validate further, use an
isolated bench with one known healthy sensor, record the LCD and passive
traffic before, during and after a single known fault and compare HH on
all observed replies. Keep existing reads at least 0.5 s apart. No induced
fault on a working installation, active ID 46 read, acknowledgement or write.
Only an independent queue observation can resolve consumption. Keep raw
captures, names, site details and vendor files private.
