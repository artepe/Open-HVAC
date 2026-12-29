# Ouflex Application Compiler

A bench prototype for the legacy 2.3.3 controller, platform 1.8.6, firmware 1.0.10.
[InternalSum](internal-sum.json) ran on one physical controller. Its result changed when
an input changed, including after a new start. **A second input write lost its reply,
the property service stopped answering and the controller restarted unexpectedly.**
Keep all actuators and loads disconnected. The [bench record](BENCH.md) separates the
observations from the open questions. This is unsuitable for a heating installation.

The compiler runs locally in Python 3.10+ without Ouflex Tool, BA Tool or Wine.
It builds new program wiring and new objects from a JSON graph. Two local inputs are required.
For schema 1, use a factory BindingApplication backup and an EK1 backup from the same
profile. The compiler checks their XML fingerprints and the digest of each required
primitive. The existing ARM implementations of the arithmetic blocks and the device
settings come from these private inputs. The repository contains no
controller image, executable library, vendor project or personal backup.

The [ClockSum experiment](CLOCK.md) keeps the factory profile and uses only local
primitive libraries as the second input. It creates internal records from fields
and checks a full minute of results by reading the generated files. It has only
been tested on the Mac.

## Offline use

Run from the repository root. Set `FACTORY` and `EK1` to local folders containing
`configurations/`, `objects/` and `primitivetypes/`. Use an unused output path.
Keep the output and all reports private.

```sh
umask 077
compiler=tools/service_pro/service/ouflex_compiler.py
graph=docs/ouman/ouflex/compiler/internal-sum.json
python3 "$compiler" audit "$FACTORY"
python3 "$compiler" audit "$EK1" --catalog
python3 "$compiler" simulate "$graph"
python3 "$compiler" compile "$graph" "$FACTORY" "$EK1" "$HOME/InternalSum"
PYTHONPATH=tools python3 tools/service_pro/service/ouflex_loader.py preview "$HOME/InternalSum/Device"
```

- **audit** checks the data model, resolves dependencies and requires byte equality after
  regenerating XML and object files. Tables and executable libraries are preserved byte
  for byte. The optional catalog lists the ID, class, instance, record offsets or ordered
  property descriptors for every object, all groups, blocks, pins, board rows and Modbus rows.
- **simulate** validates the graph and evaluates it on the computer using binary32 rounding.
  This predicts expected results only.
- **compile** first audits both inputs, then builds a fresh tree and reads every file back.
  `build.json` beside `Device/` contains the exact graph, IDs, predictions and SHA-256 lists
  for both inputs and the generated tree. Only the four application folders enter a package.
- **preview** makes the ZIP locally and checks its CRCs and the hash of each extracted member.
  The final package hash can change in [preflight](../loader/README.md) because the controller's
  own Ethernet object takes precedence.

## JSON schema 1

Use the [complete example](internal-sum.json). The root has exactly four keys.

| Key | Meaning |
| --- | --- |
| `schema` | Integer 1 |
| `name` | One program group, also the XML group, program object name and object folder |
| `variables` | 2–64 named internal analog values with finite initial values from 0 to 100 |
| `blocks` | 1–64 operations, each with a unique `name`, an `op` and exactly two ordered `inputs` |

Identifiers begin with an ASCII letter followed by up to 30 letters, digits or underscores.
Names must be unambiguous without regard to case. The supported operations are `Add`,
`Subtract` and `Multiply`. Only the single Add example has physical evidence.
The other two use corresponding local EK1 signatures and have offline checks only.
Inputs can reference variables or block names, including forward references.
An unresolved reference, feedback loop, additional key, duplicate name, hardware
reference or simulated result outside −100…100 stops the build. These are limits
of this bench compiler. They do not establish controller limits.

## JSON schema 2 and Studio clock

[ClockSum](clock-sum.json) introduces internal constants in signed hundredths
and an optional seconds source. See the [build and verification steps](CLOCK.md).
In Studio, select **Ouflex compiler → Open ClockSum**. Edit the graph or use
`SECOND()` as a source in the text editor. Reopen the compiler and choose
**Validate and simulate** to inspect the diagram. Select the factory tree and
either the library folder or the EK1 backup and choose **Compile on Mac**.
The plot now shows the outputs reconstructed from the generated files. Scrub
the minute or advance one second at a time. Clock graphs have no transfer controls.

## JSON schema 3, a whole application

Schema 3 describes a complete application with names instead of object IDs: points, all function blocks,
alarms, schedules, menus and the Modbus map. See [the design format and the three-circuit example](APPLICATION.md).
It runs offline only and has no physical inputs or outputs.

## Engineering Studio for schema 1

1. Stop live monitoring. Select **Ouflex compiler → Open InternalSum**. The project
   switch uses Studio's ordinary save and undo rules. Edit the two setpoints and
   connect them to the sum on the diagram.
2. Open **Ouflex compiler** again. Choose **Validate and simulate**. The bridge
   translates the actual block IDs and ordered ports. It rejects mappings, imported
   pins, profiles, unconnected ports, extra diagrams and unsupported blocks.
3. Choose the two private backups, then **Compile on Mac**. **Show files** opens
   the local build folder. This step makes no controller connection.
4. For an isolated, unloaded bench only, enter the controller address, confirm
   isolation and use **Check and back up**. Review the unit ID, changed map rows,
   backup, recovery plan and exact package hash. **Send to controller** requires
   a separate confirmation. A changed graph, folder, controller, map or outgoing
   package invalidates the review. The bridge runs the existing Loader once.
   Never interrupt a transfer. See the [recovery procedure](../loader/README.md#going-back).

This target does not import an arbitrary EK1 heating project, create a manufacturer
project file, compile new native machine code or generate physical output bindings.
The loader replaces the whole application. The original controller's Ethernet
object is kept. Other factory configuration, including the Modbus map, comes
from the chosen factory backup. The factory board still initializes at startup.

## Further reading

The [file model](FORMAT.md) documents the known fields, opaque regions and validation
limits. The [function blocks](BLOCKS.md) page has the catalogue of all 46 blocks, our simulation
models of them and the wiring rules. The [application base](BASE.md) page tells what an application needs
besides its program and which parts come from a backup. [A whole application](APPLICATION.md) describes schema 3. The [bench record](BENCH.md) includes unsuccessful experiments. Tests in
`tools/service_pro/service/tests/test_ouflex_compiler.py` and
`test_ouflex_loader.py` use synthetic records. `tools/service_pro/test_studio.sh`
also checks the diagram, Swift simulation and Python bridge with no controller.
