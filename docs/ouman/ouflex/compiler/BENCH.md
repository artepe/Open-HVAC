# InternalSum bench record, 28 December 2026

**Evidence boundary.** The controller executed new arithmetic and returned changing
results across a fresh application start. A write to the second input lost its
reply and an unexpected restart followed. The subsequent operator-reported power
cycles could not be independently identified in the startup log. Do not treat
this experiment as a reliability qualification.

## Starting point

- [PR 113](https://github.com/artepe/Open-HVAC/pull/113) established that an RPC
  success code alone can be misleading. The [December 27 notes](../research/LIVE-2026-12-27.md)
  document persistence checks and the base I/O alarm.
- [PR 116](https://github.com/artepe/Open-HVAC/pull/116) provided the single-package
  Loader, application boundaries, empty directory rules and previous factory/EK1
  exchanges. Its final revision also documents [one changed EK1 wire and six settings](../research/STATUS-2026-12-28.md#own-changes-to-ek1).
  These are earlier bench results. The new trial did not repeat the valve tests.
- Private inputs included the factory backup, original EK1, the active modified
  EK1, earlier object readers, XML export comparisons, connection analysis and
  Loader logs. The running XML differed from the original donor, so recovery used
  a fresh snapshot of the actual controller.

## Offline evidence

| Input | Files | Objects | Groups | Blocks | Pins | I/O rows | Slave map rows | Unit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Factory | 114 | 108 | 1 | 1 | 3 | 35 | 130 | 1 |
| EK1 | 252 | 1445 | 18 | 211 | 2092 | 35 | 299 | 9 |
| Active modified EK1 | 252 | 1445 | 18 | 211 | 2092 | 35 | 299 | 9 |
| InternalSum | 115 | 110 | 1 | 1 | 10 | 35 | 130 | 1 |

The original XML and object files round-tripped exactly. The other members were
preserved as bytes. The EK1 sample contained 104 analog value records, 16 binary
value records and 1141 softpoints. Its 403 unused pins carried the pair 0/0.
All 1279 distinct nonzero pin IDs resolved.

Four digital output records in the factory backup had a stored value of one.
The generator neutralized the stored present values, priority arrays and flags
of all 16 outputs in memory and validated the serialized copy. All three connected
pins belong to newly allocated internal objects. The corresponding implementation
library matched the one already on the controller. No output voltage was measured.

Two builds, ZIP extraction and the bundled Mac runtime gave identical generated
file hashes. A separate three-block offline graph produced Total = 18, Delta = 11
and Product = 77 from 7 and 11. That graph comprised 117 files and 30 pins and
was never sent.

During development, the first revised Loader fixtures omitted two groups used
by directory tests. Both tests failed until those groups were restored. A
corrupted backup fixture was initially rejected during parsing before the hash
test. Replacing it with a different, syntactically valid object exercised the
intended hash check. An unused import reported by Ruff was removed.

## One authorized transfer

The operator confirmed the isolated bench, disconnected actuators and loads,
and stopped other experiments. After read-only preflight the operator approved
one package and an internal-variable test. The Loader repeated preflight, saved
and read back 252 files, reconstructed the restore ZIP locally and kept the
controller's Ethernet object. No other package, firmware, bootloader or software
restart command was sent.

- Hardware profile 2.3.3, controller platform 1.8.6, firmware 1.0.10 over Ethernet.
- The package contained 58,569 bytes. Its private plan identifies it by SHA-256
  prefix `3948707a`. The generated XML SHA-256 was
  `07c4081caf4842e7a913ad08282004eed8a8431f6d3fef564a7ed700ddb7f498`.
- Unit 9 changed to 1 in the configuration. The full row comparison removed
  216 and added 47 entries. No live Modbus polling was used to prove the sum.
- At approximately 18 seconds the fresh backup was verified. The send began at
  19 seconds. Startup and the complete readback took about 117 seconds in total.
- The controller logged a successful initialization with no subsequent I/O
  configuration failure. A BACnet interface-name warning was present. Of the 115
  files, 114 matched byte for byte. Only `objects/deviceobject/deviceobject`
  differed. Its length rose from 782 to 848 bytes. Property 116 changed from
  absent rows to one row and property 154 from 13 to 14 rows. The comparison
  deliberately returned `ok=false` for review. The underlying reason is unknown.

## Execution evidence

All three names were verified via property 77. All values below were RPC property
85, type 8. The only commanded IDs were the two inputs. The result ID was never
written. A separate process with writes disabled read the first two samples.
The computer computed predictions for comparison only. The output record has
a type and a name, with zero bytes after its type field. The package did not
contain a preset result of 18 or 30.5 in that record.

| Observation | A, 9240832 | B, 9240833 | Total.Output, 549783552 |
| --- | ---: | ---: | ---: |
| First startup | 7 | 11 | 18 |
| After writing only A | 19.5 | 11 | 30.5 |
| New automatic startup before any further writes | 19.5 | 11 | 30.5 |
| Three seconds after returning A to 7 | 7 | 11 | 18 |
| Two stable read-only snapshots and final reads | 7 | 11 | 18 |

**Failure between rows two and three.** The attempt to change B from 11 to
6.25 ended with a short RPC record. No retry was made. The file service remained
available for a time, but the property service refused connections. The saved
analog table contained A = 19.5 and B = 11 at both value locations. Only offsets
142, 288, 289, 484 and 485 differed from the original table. There is no evidence
that the requested B value took effect. The file service also became temporarily
unreachable. A premature read during initialization returned property unavailable.

The controller then gave a new log with its first timestamp changing from
11:00:22 to 11:04:43 on the controller's unsynchronized clock. Initialization
completed, the same XML was present and the property service returned the third
row. The operator confirmed no manual power cycle in that interval.
The link between the failed write and the restart is temporal. The cause and
whether the entire operating system restarted are unknown.

After the successful return of A to 7, two complete readbacks 30 seconds apart
matched each other. The upload directory was empty. For the later manual
power-cycle checks the operator reported power off and on, including a dark
display. Two separate observation windows of about 132 seconds each did not
produce a new startup marker. The entire previous 1493-byte log remained equal.
Read-only checks continued to return 7, 11 and 18. This evidence cannot distinguish
a cold boot from continued operation. No further writes or restore were performed.

## Offline follow-up on 29 December

The archived analog-table hashes allow a check without contacting the
controller. Starting with the generated table, the A record with byte 142
set to 3 and both float fields at 286 and 482 set to 19.5 reproduced all
three available snapshot digests for that interval. Keeping byte 142 at 3
and restoring the original floats to 7 reproduced both pre-cycle digests
and the final digest. In all six comparisons the entire B record was left
at its original bytes. This is consistent with no persistent change to B
in those observations. It cannot exclude a transient change between
observations or determine the cause of the restart.

### Likely cause of the failed write

The controller's own analog value code was run on the computer with the two generated
records (see [the checks](FORMAT.md#checks-with-the-controllers-own-code)). A property write makes the
controller save the whole record, and that is where the generated records were faulty:

1. The compiler had cleared the display text of its records but left the number of texts at 1.
2. When the code loads such a record, it reserves eight bytes for the address and length of
   the text and leaves them undefined, because an empty text is skipped.
3. When the code saves the record, it copies up to 127 bytes from that undefined address.

| Content of new memory | Saving A = 19.5 | Saving B = 6.25 |
| --- | --- | --- |
| Zeros | Works. The table is byte for byte the one that the real controller saved | Works |
| Old data (0xCD) | Reads outside the memory | Reads outside the memory |

None of the 120 original records has an empty text inside its list. All generated
ones had. This fits every observation: A was saved, the reply to B broke off, B's record
was never changed, the property service was gone while the file service still answered,
and the control program started again about a minute later.

It is still an inference. The contents of the controller's memory at that moment are
unknown, and it is not known why B failed and A did not. In a simple imitation of the
memory handling both undefined addresses were zero. The compiler now builds its records
from fields with a real text, and the loader refuses a package with an empty one.
Both corrected records load and save without a change in the controller's code, also
in memory filled with old data. A physical test needs a new authorization.

**The program that was last sent to the bench controller has the faulty records.
Do not write to its inputs.**

### A start counter in the stored files

The two device properties that change at a start follow a simple rule. It was found on 29 December by
comparing the saved device objects of the bench controller and the original projects.

- **Property 154 counts the starts of the control program.** Its rows are `N, …, 2, 1, 4294967295`, and
  every start adds the next number to the beginning.
- **Property 116 alternates.** It has a row in all copies with an odd N and none in copies with an even
  N. A start that finds the row removes it, and the next start writes one again. Its content looks like
  leftover memory.
- All other properties of the object are equal in the copies of one application.

| Stored copy | N | Starts in between, from the start logs |
| --- | ---: | --- |
| InternalSum package | 12 | – |
| After its first start | 13 | One, log from 11:00:22 |
| After the failed write | 14 | One, log from 11:04:43 |
| After the reported power cycles | 14 | None, the log was unchanged |
| Next day, after the controller had been disconnected | 15 | One |
| Own EK1 package with six settings | 195 | – |
| After loading it and one commanded restart | 197 | Two, 10:22 and 10:29:21 |

The third and fourth copies are known by their SHA-256 only. The original file with 15 rows and
without property 116 gives exactly that digest. **So the control program did start again after the failed
write, once, and the reported power cycles did not start it.** The counter agrees with the start log and does
not depend on the unsynchronized clock. It cannot tell a cold start from a restart of the program.

The loader now reads the counter before and after an exchange. It accepts exactly these two changes and
reports the number of starts. Any other difference still needs a review.

### Generated parts that have run on a controller

Separate bench tests on 29 December, recorded as OmaLampo and OmaEro in another branch, built their own applications with
`Record.setting`, `Record.softpoint` and `TextObject.build` of this repository. We had no contact with the controller. We
compared their local packages and readbacks with the present code.

| Part | In the two packages of OmaEro | Present code |
| --- | --- | --- |
| Analog settings with limits, unit and display text | 2 and 5 | The same bytes |
| Internal points | 1 number, then 7 numbers and one on/off value | The same bytes |
| Program objects | 1 and 2. The two groups ran at the same time, each every second | The same bytes |
| Menu pages and the start page | 2 and 3, with links, settings, results and on/off texts | The same bytes |

The bench record reports that the controller started both packages, calculated right after every one of 14 setting changes
and showed the pages. An operator saw the page of the earlier OmaLampo on the display. In the 14 saved tables
only three fields differ from what we wrote: the value, its copy in priority slot 16 and the last writer, which goes from 255 to 3.

**Settings with a display text can be written again and again without the failure of 28 December.** This agrees with the likely
cause above. It is not a proof, because the applications and their records were different. The generated [base](BASE.md),
applications of [schema 3](APPLICATION.md) and on/off values of class 5 have not run on a controller.

The next [offline experiment](CLOCK.md) uses a clock source and an internal
constant so that a future test could vary an input without a property write.

## Open work

- Verify cold-start behavior and both variable updates before considering wider use. The counter
  shows a start but not its kind.
- Confirm the likely cause of the second input failure with the corrected records.
- Preserve a failed comparison and never silently ignore a changed file. The two device properties
  that every start changes are explained above.
- Validate execution periods and additional block families. Keep the hardware I/O
  and heating applications outside this arithmetic experiment.
- The recovery package was reconstructed and checked locally. A physical rollback
  of this specific test would require separate authorization.
