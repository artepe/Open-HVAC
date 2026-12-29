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
the special filename `deviceobject`. The two observed configuration IDs 592248832
and 596443136 report 140 in property 79 despite their ID classes 141 and 142.
These are explicit exceptions. Binary records also carry the class at offset 132.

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
| 116, 154 | Two mutable device properties observed to change on initial startup. Their exact update rules are unknown |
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
