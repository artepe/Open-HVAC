# ClockSum and field-based softpoints, 29 December 2026

**Offline experiment.** Only local files and a Mac simulator were used.
No controller was connected. The [earlier physical test](BENCH.md) used a
different program with analog inputs. It cannot confirm this one.

## Build and inspect

Use the same reference factory tree as for [InternalSum](README.md).
The second input can now be a directory containing just the required
`libOumanComponents.*.so` files from the local 1.8.6 profile. The compiler
checks their SHA-256 values before copying them. The verifier never loads
or executes these ARM files.

```sh
umask 077
service=tools/service_pro/service
graph=docs/ouman/ouflex/compiler/clock-sum.json
output="$HOME/ClockSum"
python3 "$service/ouflex_compiler.py" audit "$EK1" --reconstruct-softpoints
python3 "$service/ouflex_compiler.py" simulate "$graph" --second 59
python3 "$service/ouflex_compiler.py" compile "$graph" "$FACTORY" "$EK1/primitivetypes" "$output"
python3 "$service/ouflex_verify.py" "$output/Device" --build "$output/build.json"
```

The audit is optional and needs the full local tree to be checked. Compile into
an unused path. Keep outputs and manifests private. The verifier accepts a
previously trusted report to check every generated file before interpreting the
wiring. Without `--build` it interprets the supplied files on their own. A report
stored with a package provides no independent guarantee of provenance.

## What schema 2 produces

The [JSON example](clock-sum.json) uses the same names, two-input operations
and dependency rules as schema 1. Every variable is an internal constant in
−100…100 with at most two decimal places, except for one optional
`"clock.second"` source. The compiler checks all 60 possible second values
against the same result bounds. A static graph can use just numbers.

| Record | Object IDs in this example | Initial contents | Connection |
| --- | --- | --- | --- |
| DateTime | 549783808–549783814 | Seven zeros | Year, Month, Day, DayOfWeek, Hour, Min and Sec, in order |
| Offset | 549783815 | Signed word 725 | Add.B1 |
| Total.Output | 549783879 | Zero | Add.Output |

DateTime.Sec feeds Add.A. The compiler reserves seven IDs starting at
`0x20C50900` and 64 constant slots immediately after those. The constant
slot index is the position in the sorted variable list, including any clock.
Results follow the reserved range in dependency order. Connected pins use
property 85 and index 4294967295. Unused B2…B8 use object and property zero.
The group has a 1000 ms interval. All seven pins of the clock are outputs,
as observed in four DateTime instances in the local EK1 application.

The new application table contains nine 280-byte records. The factory tree
also contributes an unrelated shared text point. No analog value table, donor
graph, donor point table or precomputed sum is needed. The factory provides
the configuration, program object and physical board definitions. The generated
logic references no physical point. Board initialization can still occur if
an application is installed.

## Chained arithmetic

The [second fixture](clock-chain.json) lists the operations in reverse dependency
order. It asks for `(second - 30) * 0.25 - 1.5`. The compiler emitted DateTime,
Subtract, Multiply and Add in that order. Pin names, types and array indexes
matched all 18 occurrences of the four signatures in the original EK1 tree.
The file interpreter reproduced all 60 results from −9 to 5.75. This also
exercises a negative stored constant, an intermediate output reused as an
input and all three supported arithmetic libraries.

## Evidence and limits

- The [field encoder](FORMAT.md#softpoint-fields) reconstructed every byte of
  1,141 records across 13 EK1 tables, and both records in the factory tables.
  Ordinary lossless re-encoding alone would preserve unknown bytes and could
  hide an incorrect field model.
- Of 219 type 8 softpoints referenced by type 0 input pins with no other pin
  direction recorded for that ID, 159 held a nonzero word. This supports
  testing a stored constant as an input. An unlisted writer or a runtime
  initialization rule remains possible.
- Two command-line builds and a build through the local Swift bridge produced
  identical bytes across all 115 files and identical ZIP bytes. ZIP CRCs and
  every extracted file digest matched. The board table (35 rows) and Modbus
  table (130 rows, unit 1) matched the factory inputs. The previous InternalSum
  build reproduced its earlier package byte for byte.
- The [file interpreter](../../../../tools/service_pro/service/ouflex_verify.py)
  starts from XML pin IDs and binary records. It supplies simulated seconds
  and performs binary32 arithmetic. During compilation, connection order,
  constants and every arithmetic result must match the source graph.
  Swapping A and B1 in an addition preserves the sum, so comparing only
  the numbers would miss that change.
- The interpreter returned 7.25, 8.25 and 66.25 at seconds 0, 1 and 59.
  The Swift simulator matched two repetitions of the 60 samples and the
  next zero tick. A changed constant, a different connection, a reserved
  byte change and a modified library were rejected in their respective tests.

The Mac supplies the clock and arithmetic during these checks. Whether the
controller initializes the constant, updates Sec once per second and evaluates
the blocks in this order remains open. This branch of the Studio bridge
allows local simulation and compilation only. No observation here verifies
device execution, restart behavior or suitability for heating control.

A future, separately approved isolated bench test would need independent
readback of Sec, Offset and Total across a minute boundary, with no writes to
the calculation points. A new boot marker and a second run would be needed
to evaluate persistence. The [unexplained restart](BENCH.md) is still open.
