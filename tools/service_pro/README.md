# Ouflex Engineering Studio · OpenHVAC Service Pro

Studio is a local macOS module. The [technical report and experiments](../../docs/ouman/ouflex/studio/README.md) also describe the OuflexTool problems under Wine.

## Service Pro Studio 0.15.0 for Apple silicon

The standalone build opens **Ouman EH-203** in Finnish, with a simulated 2.16
controller. **EH-203** at the top opens the same session in a second window.
The sidebar also opens the diagram editor, the three-circuit design, local
simulation, project versions and monitoring. The point library contains 98
public templates.

Use the macOS ARM64 ZIP attached to the GitHub release. Compare its SHA-256
with `SHA256SUMS.txt`, unpack it, and open the app on macOS 15 or later.
It includes CPython 3.12.16 and pySerial 3.5. The app is ad-hoc signed and
has no Apple notarization. If macOS prevents opening it, build from the
release source using the following command on an Apple silicon Mac with
Swift, the macOS SDK and `zstd`.

```sh
tools/service_pro/build_public_studio.sh "dist/OpenHVAC Service Pro Studio.app"
tools/service_pro/test_studio.sh "dist/OpenHVAC Service Pro Studio.app"
```

The build checks pinned [CPython standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)
and [pySerial](https://pypi.org/project/pyserial/3.5/) downloads, and includes
their license notices. Set `STUDIO_DOWNLOADS` to a directory containing those
two archives to reuse a local copy. No device connection is needed to build.

The standalone app includes the native Studio and the EH-203 service window.
The additional multi-device **Service** dashboard and site-specific point
libraries require the [local template build](#local-build-and-tests) below.
Keep that build private. Both editions use Studio's local project folders.
Close one before editing a project with the other.

## Whole applications

Open **Ouflex application** to edit a design locally. The first run opens
[three heating circuits](../../docs/ouman/ouflex/compiler/APPLICATION.md).
Inspect the program groups, connections, alarms, display and Modbus map.
Start a trial to follow the temperatures in the simulated plant. The example
uses internal points and preliminary settings. It has only run in simulation.

The editor keeps drafts and versions under
`~/Library/Application Support/OpenHVAC Service Pro/Ouflex Designs`.
Keep local controller files and generated packages private.
The bench reports describe [a separate EK1 test](../../docs/ouman/ouflex/research/OMA-EK1-2026-12-29.md)
on a physical controller.

## Ouflex bench compiler

Use **Ouflex compiler → Open ClockSum** to simulate a one-minute cycle on the Mac.
The [offline clock example](../../docs/ouman/ouflex/compiler/CLOCK.md) uses local
block libraries and checks the calculation again from the generated files.

Use **Ouflex compiler → Open InternalSum** for the earlier arithmetic example.
The [compiler guide](../../docs/ouman/ouflex/compiler/README.md) covers private
template selection, offline checks, compilation and the separate, explicitly
confirmed Loader workflow. This target replaces the application on a disconnected
test bench. Review the [failed input write](../../docs/ouman/ouflex/compiler/BENCH.md)
before using it. Other blocks and I/O mappings remain outside this target.

## Programming

**Projects → Add pump summer stop** creates a new application in the current project. Open **Testing**, set a test value of 13 for the outdoor temperature and choose **Step** four times. The first observation is at time 0. After the three-second delay the request changes to 1. Next, try the values 17, 15 and 13. Going above the high limit stops the pump, the band in between keeps summer mode, and the low limit starts a new delay. Stopping removes the test values. The last samples stay visible until you reset the run, edit the diagram or start a new run.

**Projects → Add PI control and heating curve** shows an example from the outdoor temperature to the supply water request and on to the valve. The numbers in the examples were chosen for software tests. The model does not describe the physical response of a heating network.

**Diagram** and **Program** work on the same application. Click an output port on the right, then the input you want on the left. **Arrange** groups the blocks by their dependencies. **Duplicate** keeps the input connections and leaves out the I/O binding. **Check** opens the list of errors. Click a row to go to that block. A missing input or invalid limits prevent simulation.

| Action | Keys |
| --- | --- |
| Open the text editor | ⇧⌘E |
| Check | ⌘B |
| Update the diagram from the text editor | ⌘↩ |
| Start the simulation | ⌘R |
| Duplicate block | ⌘D |
| Undo / redo a diagram change | ⌥⌘Z / ⇧⌥⌘Z |
| Save a version / export text in the editor | ⌘S |

### Block program as text

Open an empty application and paste the following example into the **Program** window. Choose **Update diagram** and confirm the change. The first calculation step gives an output request of 48 %.

```text
sp = CONST(36)  ["Setpoint","°C"]
t = SENSOR(34)  ["Supply water","°C"]
e = SUB(sp, t)  ["Control error","K"]
p = GAIN(e, 24)  ["P control","%"]
y = OUT(p)  ["Valve request","%"]
```

Each line defines one block. A tag starts with a lower-case letter and may contain the letters a–z, digits and underscores. The maximum length is 48 characters. The name and unit are an optional JSON array of two strings. Use a decimal point. Blocks may refer to tags defined further down. Circular references are rejected. Replace the question marks added from the library with the tags of the sources.

**Update diagram** replaces the blocks of the open application. The same tag keeps the block's identifier and I/O binding. Changing a tag counts as a removal and an addition. Check the preview before you accept. New blocks trigger automatic arrangement. The earlier state can be restored with the diagram's undo button. The last 60 edits are available until you switch or close the project.

**Export text** writes an .ohlogic file. It contains the program logic, names and units. Use **Versions → Export backup** to keep the positions, I/O definitions and CSV references as well. A CSV reference works only with the original imported block. Studio's own language runs on the Mac. It does not produce the manufacturer's .flprj file and does not load the program into the controller.

| Block | Calculation |
| --- | --- |
| SENSOR(mean), CONST(value) | Varying measurement or a constant. A test value replaces either. |
| ADD(a,b), SUB(a,b), MUL(a,b), DIV(a,b) | Sum, difference, product and quotient. Division by zero stops the simulation. |
| GAIN(a,factor), MIN(a,b), MAX(a,b) | Gain, and the minimum or maximum of two inputs. |
| LIMIT(a,low,high), OUT(a) | Limit to the given range, or to 0–100 %. |
| GT(a,b), ALARM(a,limit) | Strict greater-than comparison. ALARM records state changes. |
| AND(a,b), OR(a,b), NOT(a) | Zero is false. The result is 0 or 1. |
| SEL(condition,true,false) | Selects an input by the condition. All source blocks are calculated on every step. |
| HYST(a,low,high) | Starts off. Switches on at the high limit and releases at the low limit. |
| TON(a,delay) | On delay of 0–86,400 whole seconds. A zero input drops the request at once. |
| PI(error,Kp,Ki) | Output 0–100 %. The integral starts from zero. The step is 1 s. Integral growth past the limit in the same direction is not stored. |

### Point library and connections

Choose exactly the right model and application version. Search works by name, group, technical tag or zero-based address. **Add measurement to diagram** adds a local measurement block and its read definition. One application can use library points from a single profile. A read definition edited by hand detaches from the profile. Simulation uses local values. **I/O and trends** reads only the bound points. It does not feed them into the simulation.

Each profile states how its points are read:

| Profile | Connection | Included |
| --- | --- | --- |
| A203 2.0.2, S203 3.0.10, C203 3.0.10, EH-203 1.22–1.x / 2.x | Modbus TCP, directly or through a gateway | Always. A checked subset of 42 points |
| EH-800, EH-800B | USB service port | Always. 28 measurements for each model |
| C203 1.5.4 | Modbus TCP, or the Mini USB service port | Builds made with a C203 map: 707 numeric points over Modbus and 749 over USB |
| S203 3.0.10 | Mini USB service port | Builds made with an S203 map: 640 points |
| Ouflex | Modbus TCP 502, or RPC over the network | Builds made with a point map from your own controller |

Calendar blocks and bit masks are left out of this library. Enumerated state codes are shown as numbers. Check the circuit's operating mode and sensor faults separately on the controller. The addresses and word lengths of C203 1.5.4 and 3.0.10 differ. The unit ID of an Ouflex belongs to the loaded application: 9 with EK1, 1 with the factory application.

## Try it without a controller

1. Open **OpenHVAC Service Pro Studio**. Studio opens the latest project or the six-block heating example. You can open it again from **Projects → Heating example**.
2. Choose **Simulate**. Watch the measurement and the valve request in the diagram. **I/O and trends** shows a chart of the selected point. **Alarms** shows the example's high-limit alarm being raised and cleared.
3. Choose **Stop**. Change the local value of the Setpoint block, drag a block to move it and choose **Save**. Start the simulation again.
4. **Service** opens the familiar service window in the same app. Its top bar leads back to Studio. The service window uses the old program's own functions and data folder. It may also contain write functions. Do not use the original and this copy side by side on the same site.

### Ouman EH-203 in Studio

Choose **Ouman EH-203** in the Studio sidebar, or open **Service → EH-203 · Emulaattori**.
Both views use one local session and the same Finnish LCD, menus and editor as the
[web console](../eh203_panel/README.md). A new session starts in **Harjoitustila**
with synthetic EH-203 2.16 values, no serial adapter and an in-memory change log.
The example measurements are a fixed sample. Changing a setpoint exercises the
controller menus and verification steps without modelling a building's thermal response.

Use **G** to select L1, L2 or LV, **Enter** to open a menu, **↑ ↓** to browse,
**− +** to adjust and **Esc** to return. Review the old and new values before
confirming. **Muutosloki** offers undo for eligible changes. **Aloita alusta**
resets the simulation. The other tabs include measurements, settings search,
heating curves, operating modes, clock and weekly programs, and connection details.

**Yhdistä säätimeen** opens the RS-232 adapter picker. Close other readers first.
The default is read-only. Enabling changes applies to one session and each change
still requires confirmation. Simulation values never transfer to a device.
A new session invalidates open edits. Missing hot water supply or target readings
lock the hot water controls. **Katkaise yhteys** releases the port and opens a fresh
simulation. The panel reconstructs the display from readings and cannot acknowledge alarms.

### Your own diagram and connection file

Create a project from the **Projects** menu. Add applications with the plus button in the sidebar. Name the project and the selected application in the **Versions** view. Add blocks to the diagram, choose the receiving block and pick a source for each input on the right. **Unconnected** detaches the input. Feedback loops are not accepted.

**Import connection CSV** creates a separate project. Use Open-HVAC's [nine-column file](../../docs/ouman/ouflex/offline/README.md). Try the [synthetic example](example.csv). Check the column order, because the language of the headers can vary. The same object, property and index triple links ports together. A dashed line marks a shared reference, an arrow a direction you defined yourself. An object numbered zero stays in the port details without a connection. From the port details you can also jump to another application. Search works by name, port or reference.

A CSV block shows the source's description. Its executable function and Modbus address are not inferred. CSV import requires UTF-8 encoding and a comma as the separator. The file limit is 4 MB, at most 15,000 ports and 1,500 blocks.

### Simulation limits

The local model calculates the connections once a second in dependency order. A measurement varies sinusoidally ±2 units around its mean. A setpoint is constant, a difference is A − B and a gain multiplies the input by its local factor. An output is limited to 0–100 %. An alarm activates when the high limit is exceeded. A missing input prevents starting. The simulation has no device connection, no physical actuator and no manufacturer PID model. No invented results are created for CSV blocks.

![Trend of the simulated supply water](../../docs/ouman/ouflex/studio/trend.png)

### Monitoring and logs

1. Check the details of each point in the site's own map. In the diagram, choose **Monitor an I/O point** and the connection: Modbus TCP, Ouflex RPC, C203/S203 USB or EH-800 USB. A USB or RPC point is defined by its object and property, or by its measurement number. A Modbus point needs the read function and the **zero-based** address. FC01 and FC02 read bits. FC03 and FC04 read one register, or two consecutive registers for an I32/U32 value, high word first. Choose the sign and divisor, or the experimental EK1 alarm word.
2. Enter the IP address, port and unit ID under **I/O and trends**. USB controllers are found automatically, so close the USB connection in the Service window first. Start only on a site you are allowed to use, and confirm reading separately. The target is not saved in the project file. The active application can have 1–64 monitored points.
3. A new round starts three seconds after the previous one ends. The time budget of a round is 2.5 s for Modbus and 2.5 s plus 0.1 s per point for Ouflex RPC. An error marks the point as failed and breaks its trend line. The other points continue. Short changes can be missed. This is sampled monitoring.
4. **Export trend** saves at most the last 300 successful samples of the selected point. The CSV contains the UTC time, source type, block identifier, period and value. A new monitoring session or simulation starts a new series.
5. A binding on a high-limit block compares the value read with its local limit. With an EK1 binding the state follows the activity of the alarm word, and the priority and group are shown with it. The alarm history keeps the project's 500 latest events with their source details. The first active observation is recorded. The time comes from the Mac. **Import EK1 message log** shows a local `msgdata.dat` file as a separate preview, in the order of its storage slots. No acknowledgement is sent.

### Saving and restoring

**Save** (⌘S) creates a new snapshot. A changed draft is also saved when you switch projects and when you quit normally. **Versions** compares the selected snapshot with the draft. A restore first saves the draft and then the restored state as a new version. A restore affects only the local project.

**Export backup** produces a single-version `.ohstudio` file (JSON, version 1, at most 16 MB). **Open backup** gives it a new project identifier. The copy contains the diagram, the ports and the point definitions. The event log, earlier versions and trends are not included. The first start copies the earlier history into the new folder `~/Library/Application Support/OpenHVAC Service Pro/Engineering Studio 0.9/`. After that, the 0.8 and 0.9 projects evolve separately. Version 0.8 cannot open all the new block types. Projects saved with Finnish block names by earlier builds still open. Protect the folder like any other site-specific data.

### Switching between workspaces

Use ⌥⌘2 to open the service window and ⌥⌘1 to return to Studio. In the point library, ⌘F focuses the search field. You can combine a group, a name and a unit in the same query. Changing the Ouflex address or switching serial ports clears the corresponding edit permission. EH-203 and Ouflex start in monitoring mode.

### The original OuflexTool

Open **OuflexTool** and, if needed, choose Wine, the Wine prefix and the installed program's `ProjectManager.exe`. Detection looks in the usual Ouman folders of Studio's own prefix and of `~/.wine`. It checks where the files are and some of the files that come with the program. Check the program's origin and licence yourself. **Open .flprj** asks Wine to use the program associated with that file extension. Both actions need the user's confirmation. Use only trusted projects. The Windows installation of OuflexTool did not complete on the tested M1 Mac.

## Local build and tests

For the full Service dashboard, use your own Service Pro app (0.8 or later), which contains `Service/launch.py`, the Ouflex module, the icon and Python 3.12. The main branch on GitHub does not contain this local runtime package. The build was tested on macOS 27.2 with Swift 6.4.4. The target path must be empty.

```sh
tools/service_pro/build_studio.sh "$HOME/Desktop/OpenHVAC Service Pro Studio.app" "dist/Studio.app" \
  "$HOME/Desktop/OpenHVAC Service Pro C203.app/Contents/Resources/Service/c203.json"
tools/service_pro/test_studio.sh "dist/Studio.app"
```

`test_studio.sh` tests the built app with its own Python. Without an argument it tests the sources of the checkout with `python3` and needs only Swift and `pyserial`.

With Node, Chrome and `playwright-core` installed, run `node tests/eh203_studio_browser.cjs "dist/Studio.app"`
from the repository root to exercise the packaged panel in isolation. The test uses a temporary
data directory, mocks the adapter list and blocks attempts to open a serial port.

To update an existing Studio without losing its private point library, pass `--keep-catalog` instead of supplying maps. This copies the existing library exactly. Keep the resulting app private. Run `test_studio.sh` on it before replacing your previous build.

If Studio cannot open the recovery draft it saves the original bytes under **Versions** before trying the example. If this fails it leaves the draft in place. A warning in the status bar means you should use **Save as…** to save a separate file.

These options follow the target path.

| Argument | Adds |
| --- | --- |
| a third path, or `--c203 FILE` | The C203 1.5.4 map: Modbus and USB points in the library, names in the service view |
| `--s203 FILE` | The S203 3.0.10 map: USB points in the library, names in the service view |
| `--keep-catalog` | The complete existing Studio catalog from the template |
| `--ouflex FILE` | The point map read from your own Ouflex (`mbslave.json`) |
| `--eh203 FOLDER` | Override the bundled EH-203 sources with another compatible Open-HVAC checkout. Defaults to this repository |

Without the maps the point library has 98 points. The builder assembles a new, locally signed app. The source Service folder may contain site-specific data. Keep the built app private. The Windows installer, Wine, the licences and the manufacturer's component library are not part of the source code or the build.

`macos/OpenHVACApp.swift` is based on Open-HVAC's `feature/service-pro-v05` branch, commit `2dc239a`. Studio shows a native SwiftUI window. The local Python service starts when the EH-203 workspace or the service window is opened. Studio uses separate short-lived processes of the same Python runtime. Requests and replies pass as JSON over the standard streams. The EH-203 panel listens on the local loopback interface.
