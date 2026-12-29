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

Tags include `N` for IDs, `I` for text, `O` for enumerations, `P` for booleans,
`K` for bit fields and `Q` for priorities. Numeric and compound tags are preserved.
The reader records the tag per occurrence. It does not convert an arbitrary compound
value into a scalar. Priority rows use zero-based indexes, with slot 15 corresponding
to priority 16. In the observed outputs the first value 0 denotes an unused slot,
1 a binary payload and 2 an analog payload. These are storage tags, distinct from RPC
types. Some pin and register properties exist at runtime only. The reader lists
the observed exceptions by class in `check_property`.

## Binary tables

All three tables are concatenations of fixed-size records with no separate header
in these samples. Integers and binary32 floats use little-endian order. The common
prefix comprises the ID at 0, 128 name bytes at 4 and the class at 132. A new
name is NUL-padded. Unchanged records retain the original padding.

| File | Stride | Additional fields |
| --- | ---: | --- |
| `OBJECT_ANALOG_VALUE.bin` | 1276 | Float at 286, high and low template limits at 290 and 294, priority table at 298. Slot 15 has a 32-bit tag at 478 and float at 482 |
| `OBJECT_BINARY_VALUE.bin` | 1278 | Byte at 286, priority table at 287, final tag at 467 and value at 471 |
| `OBJECT_SOFTPOINT.bin` | 280 | 16-bit type code at 146. Observed 8, 29 and 10. Type 8 produced an RPC real-valued result |

Priority entries are 12 bytes. Inactive payload bytes may be nonzero and are
retained. Two fixed regions at 508 and 1148 in the selected analog donor held old
labels. The generator clears the first and replaces the last with the new name.
The remaining opaque fields come from the donor, including offset 142. In the
physical experiment that byte in A changed from 255 to 3 after a scalar write.
Its significance remains unknown. No checksum field had to be recalculated to
start the tested graph. This does not exclude other integrity checks. ZIP CRCs
and external SHA-256 manifests belong to the transport and verification layers.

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
| 140 | 2 | Word 0 or 1. Meaning unconfirmed |
| 142 | 2 | Word 255, or 8 and 12 on two groups of 26 numeric buffer points |
| 144 | 2 | Word 5 in these softpoints |
| 146 | 2 | Data type 8, 29 or 10 |
| 148 | 128 | Zero for numeric and binary records. One type 10 record held a NUL-padded byte string |
| 276 | 4 | Signed little-endian word. Hundredths for type 8, 0 or 1 for type 29 and zero in the text sample |

All 856 type 8, 284 type 29 and one type 10 records were reproduced from
these fields. Of 804 numeric points with word 255 at offset 142, 800 agreed
exactly with the project value times 100. Four more agreed after rounding.
Tie handling is unknown. The compiler rejects inputs with excess precision.
Of the other 52 numeric points, 36 differed from their project defaults and
16 agreed. The file value can reflect runtime state. The reader exposes
`stored_scalar` separately from the live present value.

All 253 available binary project values matched the unscaled word. The
remaining 31 lacked a project value. For type 10, only the Units string
was observed. Its internal grammar and other uses are unknown. Generated
[ClockSum](CLOCK.md) points use only type 8 and words 0, 255 and 5 at
140, 142 and 144. This variant accounted for 562 exact EK1 matches.

For comparison, in the 104 analog and 16 binary value records the word at
144 matched the project access level in all 120. Offset 140 agreed with
the out-of-service field in 119. At offset 499 the analog unit word agreed
in 103 of 104 records. Preserve exceptions and avoid inferring universal
semantics from these correspondences.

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
