# Legacy Device file model

Scope is the local factory and EK1 trees from device 2.3.3, controller platform
1.8.6 and firmware 1.0.10. Offsets below count from zero. The [Python model](../../../../tools/service_pro/service/ouflex_model.py)
implements the observed layouts. `audit --catalog` exports the complete structural
inventory of a particular local tree. It preserves unknown data. It cannot infer
the meaning of every property, native memory field or alarm rule.

## File roles and dependencies

| Path inside Device | Role observed in this profile | Build policy |
| --- | --- | --- |
| `configurations/applications.xml` | Scheduled groups, primitive instances, object/property links and unconnected pins | Generate from the ordered graph |
| `configurations/ioextensionbus/BaseCard.txt` | Base board configuration and channel object IDs | Retain factory file and matching objects as a set |
| `configurations/mbslave/mbs_tcp.txt` | TCP slave register map | Retain factory map, compare to running map, no new register assignments |
| `configurations/modbus/DUMMY.txt`, `modbus2/DUMMY.txt` | Two master bus placeholders with zero channel rows in these samples | Preserve both |
| `objects/deviceobject/deviceobject` | Device identity and mutable device properties | Preserve the base object, compare after startup |
| `objects/basicobjects/configurationobjects/` | Ports, network services, user settings, bus configuration, units | Preserve including `first/`. Replace EthernetPort with the current controller's object |
| `objects/basicobjects/processobjects/` | Physical points and shared process value tables | Keep channel definitions. Set neutral priorities in the private copy and add analog value records for schema 1 |
| `objects/basicobjects/programobjects/Object*` | Class 16 program objects, one name per application | Match property 77 to the group name |
| `objects/basicobjects/alarmobjects/`, `fileobjects/`, `shadowobjects/realobjects/` | Shared alarm, file and remote object storage | Preserve originals and create required empty directories |
| `objects/<group>/objects/` | Group-specific point records and softpoints | Generate the output table for the new group |
| `objects/<group>/alarmobjects/`, `shadowobjects/realobjects/` | Group alarm definitions and remote point folders | Create even when unused |
| `primitivetypes/<filename>.so` | ARM ELF shared objects implementing the XML primitives | Copy only the referenced local implementations after checking their fingerprints |
| `logs/` | Mutable message data and counters when present | Back up and compare. Start a generated application with an empty directory |
| `bin/`, `lib/`, `version/`, `languages/`, `objecttypes/` | Existing platform program, libraries, version metadata, languages and type definitions | Outside the four exchanged folders. Never included in the ZIP |

Presence in both samples alone does not establish that a file is strictly necessary.
The [earlier loader tests](../loader/README.md) established the empty-directory
requirements and the failure caused by mixing different I/O definitions.

## Object identifiers and text

The high 10 bits of an unsigned 32-bit ID select a class. The low 22 bits select
the instance. All file IDs in the samples agree with property 75. Class 8 uses
the special filename `deviceobject`. Objects of the ID classes 141 and 142 report 140 in
property 79. These are explicit exceptions. Binary records also carry the class at offset 132.

| Class | Interpretation from names, file context and use |
| --- | --- |
| 0, 1, 2 | Analog input, output, value |
| 3, 4, 5 | Binary input, output, value |
| 8, 9 | Device and alarm/event definitions |
| 16, 17, 29 | Program, schedule, structured view |
| 128, 132, 133, 134 | Serial ports, users, file/log objects, Ethernet |
| 131 | Softpoints, including intermediate results and internal state |
| 135–138 | SMS, service settings, BACnet settings and a special process point |
| 140–142 | Bus and network configuration. See the property 79 exception above |

Each text header has the form `!<property>~<tag>:<extent>;`. A row starts with
`{<index>;` followed by zero or more `#<bytes>;` lines. Keep duplicate headers,
row order, the final newline flag and LF or CRLF. Read to the final semicolon of
each value line. Extent −1 commonly has no rows. Extent zero can have one row.
Bit counts and array lengths cannot be validated by one universal extent rule.
The parser preserves raw bytes and fails a round trip if normalization changes them.

| Property | Meaning in the relevant objects |
| --- | --- |
| 75, 77, 79 | Object ID, name and declared class |
| 81, 85, 87 | Out of service, present value, priority array |
| 104, 111 | Relinquish default and status flags |
| 154 | On the device object a counter of the starts of the control program: `N, …, 2, 1, 4294967295` |
| 116 | On the device object a row that every second start writes and the next one removes. See the [bench record](BENCH.md#a-start-counter-in-the-stored-files) |
| 661 | Manual state exposed by the runtime for outputs |
| 677 on 592248832 | Modbus unit ID |

The controller's own file code gives the letter of each data type:

| Letter | Type | Letter | Type | Letter | Type |
| --- | --- | --- | --- | --- | --- |
| `P` | 1 boolean | `G` | 8 real | `V`, `X`, `Y` | 17, 19, 20 |
| `A` | 2 unsigned, 8 bits | `H` | 9 double | `S`, `T` | 21, 22 |
| `B` | 3 unsigned, 16 bits | `I` | 10 text | `Q` | 23 priority table |
| `C` | 4 unsigned, 32 bits | `J` | 11 | `W`, `U` | 24, 25 |
| `D` | 5 signed, 8 bits | `K` | 12 bits | `R` | 27 |
| `E` | 6 signed, 16 bits | `L` | 14 date | `N` | 28 object ID |
| `F` | 7 signed, 32 bits | `M` | 16 | `O` | 29 enumeration |
| `0` | 0 no value | `1` | 26 null | `Z` | 30 references |

The reader records the tag per occurrence. It does not convert an arbitrary compound
value into a scalar. Priority rows use zero-based indexes, with slot 15 corresponding
to priority 16. In the observed outputs the first value 0 denotes an unused slot,
1 a binary payload and 2 an analog payload. These are storage tags, distinct from RPC
types. Some pin and register properties exist at runtime only. The reader lists
the observed exceptions by class in `check_property`.

**A text must not contain `;`.** The controller's reader ends the value at the first
semicolon, so it loads the original description `Sarjaportti 2 (A1;B1)` as `Sarjaportti 2 (A1`.

### New text objects from fields

`TextObject.build(id, name, **values)` in the [Python model](../../../../tools/service_pro/service/ouflex_model.py)
writes a whole object from named values. The order, type and default of each property come from
empty objects that the controller's own code creates and saves. Every class starts with 75, 77, 79,
517, 518, 553, 560, 586 and 654. The other properties follow in this order:

| Class | Properties |
| --- | --- |
| 0 analog input | 28 31 660 36 103 81 118 117 69 65 106 22 567 568 85 28 665 667 669. Property 28 is written twice |
| 1 analog output | 87 28 111 31 660 36 103 81 104 117 69 65 106 22 85 |
| 3 digital input | 85 28 31 660 36 103 81 46 4 84 |
| 4 digital output | 87 28 31 660 111 36 103 81 46 4 84 66 67 104 85 |
| 9 alarm | 28 37 72 83 78 36 35 0 17 130 538 617 539 540 541 613 618 635 638 640 639 660 |
| 16 program | 92 90 111 81 28 561 563 |
| 17 schedule | 85 28 32 604 588 543 174 54 593 88 111 103 81 535 |
| 29 view | 28 207 208 211 210 566 |
| 128 serial port | 28 111 525 526 527 528 529 530 579 |
| 132 user | 583 659 584 585 655 656 657 658 576 614 |
| 133 log | 521 522 524 552 |
| 134 Ethernet | 28 111 544 683 545 546 547 681 548 549 684 682 550 551 581 579 670 |
| 135 text messages | 28 554 555 605 556 557 558 559 569 570 653 |
| 136 service | 28 564 565 587 589 590 609 608 |
| 137 BACnet | 28 572 573 64 63 574 575 577 578 581 554 |
| 138 multiplexer | 85 111 54 582 |
| 140 I/O bus | 28 594 599 595 581 554 596 597 598 611 610 680 |
| 141 Modbus TCP server | 28 649 650 651 647 648 652 676 677 581 646 |
| 142 SNMP | 28 546 581 689 |

- All 334 different local originals of the classes 0–29 and 138 come out the same after they have been
  taken apart into fields and built again. One damaged file from an old test is the only exception.
- The configuration objects of the factory application also come out the same, with three exceptions:
  two serial port descriptions contain `;`, and the BACnet object lacks the empty lists 586 and 654.
- The controller's code loads and saves a new object of every class without a change.
- Values that the code leaves empty but every original has are set as in the originals: alarm
  property 37 = 65, 35 = 0 = 255, program property 90 = 2, and `0` or `0.0000` at the last
  priority of an output.

The parts whose meaning is known from use in the two projects:

| Class | Property | Content |
| --- | --- | --- |
| 9 | 78 | The watched property of another object: `106`, ID, property, `4294967295` |
| 9 | 83 | The rule. First number 65, second the delay in seconds that also is in the block's input |
| 9 | 613, 538, 617 | Alarm group, priority and category (7 sensor fault, 21 I/O bus) |
| 9 | 638 | The object whose value the alarm message shows |
| 9 | 586, 660 | Text of the alarm and its code |
| 9 | 635, 662 | Whether the alarm is in use. EK1 clears 635 for sensors that are not selected. 662 is the on/off state in the menus |
| 29 | 211, 210, 566 | One row of the menu page each: target, label and presentation |
| 17 | 604, 588, 543 | Weekly program from Monday (7 rows), special days (7 rows) and exceptions |
| 138 | 54 | The points that get the value of property 85 |

One day of a weekly program is a row `count|hour|minute|second|hundredths|letter|value|…`. The five last
parts repeat for each change, and an empty day is `0`. An exception is a row
`0|0|year|month|day|weekday|1|hour|minute|second|hundredths|letter|value|priority`. The controller's code
loads and saves both forms unchanged, and it keeps only the first change of an exception. No original
has entries, so the forms come from the code and not from a running controller.

The presentation of a menu row is a list of `KEY=value` parts that begin and end with `{`:

| Key | Meaning |
| --- | --- |
| `PT` | Kind of row: 1 submenu, 2 value, 3 editable value, 4 built-in page (`IN=presetcontrol` is the heating curve), 5 alarm list, 7 command, 10 version, 14 contrast, 16 heading |
| `VO` | The object that a submenu row shows beside its text, an alarm or a schedule |
| `PI` | Property of the target |
| `MI`, `MA` | Limits of an editable value |
| `UN` | Unit as an index to the text point `Units`: 0 °C, 1 %, 2 s, 3 min, 4 bar |
| `DS` | Number of decimals |
| `EN(…({` | Names of the states, `text#number`, separated by `$` |
| `AL` | Access level that sees the row |
| `VR`, `V2` | The row is shown when `ID\|property\|comparison\|value` is not true. 0 is "equal" and 5 "not equal". `OP=1` joins two rules |

`PT`, `PI`, limits, units, decimals and state names agree with all rows of both projects.
The direction of `VR` follows from the sensor and actuator selections, which hide unused rows. It has
not been tried on a display.

### Alarms and schedules at run time

These rules come from the controller's own code, run on the computer. The alarm engine is a library of
the platform (`lib/runtime/libalarmeventengine.so`) and the schedule an object type.

Schedule:

- The present value is the last change at or before the present time. The search goes back over the same day and
  the six days before it. A value therefore stays over midnight until the next change.
- If the whole week has no change, the value is property 174, or no value at all when that is empty.
- With property 81 on, the schedule keeps its stored value.

Alarm:

- The engine goes through all alarms every 450 ms. The first round comes 10.8 s after its start.
- The source reaches the alarm value of property 83 or leaves it. The entry or exit delay then runs in whole seconds.
  With the delay 0 the decision is immediate.
- A decision takes effect on the round after it: event state 36 becomes 2 or 0, the acknowledged bits (0) change,
  130 gets the time and 632 becomes 0. A delay of 5 s shows after about 5.9 s.
- The acknowledged bits are 0x80 for the change to alarm, 0x40 to fault and 0x20 back to normal. Becoming active
  clears 0x80, and returning clears 0x20.
- 632 = 1 acknowledges. It sets 0x80 while the alarm is active and 0x20 otherwise. That round ends there, so
  the other alarms wait for the next one. Property 675 of the device object acknowledges all alarms.
- A change of the source on the very round when a decision takes effect goes unnoticed until the next change.
- 539 names the changes that need an acknowledgement. With 0x80 in it the alarm does not return to normal before
  that. All alarms of EK1 have 0.
- A sensor fault of the source turns off its other alarms, except those of category 7. A bus fault turns
  off all of them. An alarm that is already active stays.
- The engine writes the state of the alarm light and sounder to the properties 633 and 634 of the device object.

| Rule | Evidence |
| --- | --- |
| Present value of a schedule | Our model gave the same value for 3000 random weeks |
| Delays, states, acknowledgements | Our model gave the same states for 12 alarms in 504 000 comparisons with random changes and acknowledgements |
| 539, 617 and faults of the source, 633, 634, 675 | Read from the code, not run |
| How often the main program works out a schedule | Unknown. The simulation does it once a minute |

[The simulation](BLOCKS.md) has both objects. It does not yet have the exceptions and special days of a
schedule or the effect of a sensor fault on an alarm.

## Binary tables

All three tables are concatenations of fixed-size records with no separate header
in these samples. Integers and binary32 floats use little-endian order. The common
prefix comprises the ID at 0, 128 name bytes at 4 and the class at 132. A new
name is NUL-padded. Unchanged records retain the original padding.

| File | Stride | Class |
| --- | ---: | ---: |
| `OBJECT_ANALOG_VALUE.bin` | 1276 | 2 |
| `OBJECT_BINARY_VALUE.bin` | 1278 | 5 |
| `OBJECT_SOFTPOINT.bin` | 280 | 131 |

The map of the value records was made by changing every byte of an original record
and letting the controller's own object code load it (see [Checks](#checks-with-the-controllers-own-code)).

| Analog | Binary | Width | Field |
| ---: | ---: | --- | --- |
| 0, 4, 132 | same | 4, 128, 2 | ID (property 75), name (77), class (79) |
| 134, 136 | same | 2, 4 | Properties 517 and 518, zero in all samples |
| 140 | same | 2 | Property 553, 1 for a value that is kept in the file |
| 142 | same | 2 | Property 560, the last writer. 255 none, 3 the property service |
| 144 | same | 2 | Access level of the object |
| 146–157 | same | 12 | Leftover memory addresses. Loading ignores them |
| 158 | same | 128 | Description (28) |
| 286 | 286 | float / 1 | Present value (85) |
| 290, 294 | – | float | Maximum (65) and minimum (69) |
| 298 | 287 | 192 | Priority table (87), 16 entries of 12 bytes: a 32-bit tag and the value |
| 490, 491, 492 | 479, 480, 481 | 1 | Status flags (111), reliability (103), out of service (81) |
| 493 | 482 | float / 1 | Relinquish default (104) |
| 497 | 483 | 1 | Event state (36) |
| 499 | – | 2 | Unit (117) |
| 501 | – | float | Smallest reported change (22) |
| 505 | 507 | 2 | Access level for writes while out of service |
| **507** | **509** | 1 | Number of display texts (586) |
| 508 | 510 | 5 × 128 | The display texts |
| 1148 | 1150 | 128 | Code text (660) |

The binary record has further bytes at 484–506. The controller never uses 484–496 and
498–505. Bytes 497 and 506 are 1 in all samples. All 120 analog and 18 binary original
records of the local copies are equal byte for byte after they have been taken apart
into these fields and packed again, except for the leftover addresses in six records.
The compiler builds its settings from the fields (`Record.setting`) and copies no
original record. No checksum field had to be recalculated to start the tested graph.
ZIP CRCs and external SHA-256 manifests belong to the transport and verification layers.

**Every text inside the list must have content.** When the controller loads a record it
reserves memory for the list but skips an empty text without setting its address. The
next save reads from that undefined address. The first compiler version left the number
at 1 and cleared the text. See the [bench record](BENCH.md#likely-cause-of-the-failed-write).

## Softpoint fields

The optional `audit --reconstruct-softpoints` path starts with an empty
280-byte buffer per record and packs the decoded fields. It compares all
bytes, including reserved space. The regular reader continues to preserve
opaque bytes. Counts here are from one local EK1 backup compared by object
ID to the corresponding project file.

| Offset | Width | Observed encoding |
| ---: | ---: | --- |
| 0, 4, 132 | 4, 128, 4 | Common ID, name and class 131 |
| 136 | 4 | Zero in the sample |
| 140 | 2 | Property 553, 1 for block state that is kept in the file |
| 142 | 2 | Property 560, the last writer. 255, or 8 and 12 on the buffer points of two heating groups |
| 144 | 2 | Access level, 5 in these softpoints |
| 146 | 2 | Data type 8, 29 or 10 |
| 148 | 128 | Zero for numeric and binary records. One type 10 record held a NUL-padded byte string |
| 276 | 4 | Signed little-endian word. Hundredths for type 8, 0 or 1 for type 29 and zero in the text sample |

All 856 type 8, 284 type 29 and one type 10 records were reproduced from
these fields. Of 804 numeric points with word 255 at offset 142, 800 agreed
exactly with the project value times 100. Four more agreed after rounding.
The controller multiplies the 32-bit float by 100 in 32-bit precision and drops the
decimals. So −2.37 is saved as −236. This rule gave the result of the controller's
code for all 2175 tried numbers. The compiler rejects inputs with excess precision.
Of the other 52 numeric points, 36 differed from their project defaults and
16 agreed. The file value can reflect runtime state. The reader exposes
`stored_scalar` separately from the live present value.

All 253 available binary project values matched the unscaled word. The
remaining 31 lacked a project value. For type 10, only the Units string
was observed. Its internal grammar and other uses are unknown. Generated
[ClockSum](CLOCK.md) points use only type 8 and words 0, 255 and 5 at
140, 142 and 144. This variant accounted for 562 exact EK1 matches.

For comparison, in the 104 analog and 16 binary value records the word at
144 matched the project access level in all 120. At offset 499 the analog unit
word agreed in 103 of 104 records. An earlier version of this page linked offset 140
to the out-of-service field, because the two agreed in 119 records. That was wrong:
out of service has its own byte at 492 or 481.

### Properties 553 and 560

Each part of the control program has a number, and an object keeps the number of the
part that wrote it last in property 560. Number 3 is the property service: after an RPC
write on the bench controller the point `HotWaterControl.DHWAnticipationSensorSel` had
changed from 255 to 3. The other numbers follow from where they occur in the copies.
8 and 12 are on the points of the two heating groups, 9, 11 and 13 on their alarms,
5 on sensor fault alarms, 1 on bus configuration objects and 2 on network services.
None of the object libraries makes a decision from the number.

Property 553 is 1 for settings and for block state that must survive, and 0 for results
and I/O. The analog value code changes the property when it is written: 255 after a write
at another priority than 16, unless it is 1. That 1 means "saved when it changes" is an
interpretation. The part that reads it is in the main program, which is not available here.

## Checks with the controller's own code

`ouflex_objects.py` runs the object libraries of a local firmware copy on the computer.
[ouflex_arm.py](../../../../tools/service_pro/service/ouflex_arm.py) translates their ARM code to Python,
and the files exist in memory only. The check loads each object of an application and
lets the controller's code save it again:

```sh
python3 tools/service_pro/service/ouflex_objects.py "$FIRMWARE" "$DEVICE"
```

`$FIRMWARE` is a private folder with `lib/default` and `objecttypes`. Of the 1444 objects of
the tested EK1 application 1403 are saved with the same content. The other 41 have known causes:

| Objects | What the controller saves differently |
| ---: | --- |
| 11 | A schedule that has never run gets its first present value |
| 2 | The two serial port descriptions with `;` are cut |
| 27 | A softpoint in hundredths drops by 0.01 because of the rounding rule |
| 1 | The BACnet object gets two empty text lists |

In other local copies, outputs with status flag 2 lose the flag, and a digital output
with an empty priority table gets its present value at priority 16.
New memory is filled with old data during the check, and guard bytes around each block
reveal a write outside it. Two kinds of digital point texts are read from odd addresses.
The result is the same whether the processor turns such a word around or the operating
system corrects it.

## Execution and references

The XML declaration, two-space indentation, CRLF and absent final newline reproduce
the factory and EK1 XML bytes. The count element and each group's primitive count
must match. Each library name resolves by appending `.so`. A group runs with its
declared priority and execution interval. Some original blocks carry their own
interval. The generated group uses priority 0 and 1000 ms. Actual jitter was not measured.

Each pin holds a name, type, object ID, property ID and array index. The observed
arithmetic signature has inputs A, B1…B8 with type 0 and Output with type 1.
The compiler connects A and B1, leaves B2…B8 at object/property 0/0 and connects
Output to a new softpoint. Property 85 and index 4294967295 select each complete
scalar. An original nonzero object with property 0 is possible. Pin types 2 and
4 occur on bindings and internal state in the originals. The compiler does not
infer a universal direction for those types.

For schema 1, analog IDs begin at 0x008D0100 in sorted variable order. Result IDs begin at
0x20C50800 in dependency order. A checked program object names the new group.
There are no XML references to board points and no Modbus rows for the new IDs.
The result is a softpoint with no precomputed sum stored in the output table.

BaseCard rows have 19 integer fields. The first is a physical object ID.
Slave rows have 11 fields in the observed order of object ID, poll register,
poll interval, data register, mask, register count, data type, signed flag,
property, scale and access flag. ID zero with properties 632 or 688 is a special
case in both maps. The loader compares complete rows as multisets, reports unit
changes and retains both raw file digests. Formats outside the observed profile,
arbitrary alarm dependencies, all UI strings and the meaning of undocumented
binary bytes remain open.
