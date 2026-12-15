# Ouflex Tool engineering project on the controller

When Ouflex Tool sends an application to the controller, it also stores its own project file there:
`/root/tool_data.zip`. Ouflex Tool's "upload tool data from device" function opens that file. It
can be read without Windows or the vendor tool, so the complete engineering view is available on
macOS and Linux. Reading it is read-only and uses the DEVICE file download (procedure 5) already
used for other files.

Status: 🟢 read and decoded from the physical bench controller (EK1 1.1.2, project dated 2016).
🔴 editing and sending a project back are not implemented.

## File format

| Layer | Content |
|---|---|
| `tool_data.zip` | Despite the name, a **7z** archive. Its header is unencoded and it has one folder with one LZMA2 coder (property byte `0x16`). It holds a single file, `device.dev`. |
| `device.dev` | A .NET BinaryFormatter stream (MS-NRBF) whose root object is `OuFlex.DeviceManager.OuFlexDevice.COuFlexDevice` |

The bench file was about 0.5 MB packed and 7.9 MB unpacked, with 134 281 serialized objects.
Inherited fields appear as `BaseClass+m_Field`. Collections are `List<T>` (`_items`, `_size`) and
`Dictionary` (`KeyValuePairs`). Enums are `{value__}`.

## What the project contains

| Path from `COuFlexDevice` | Meaning |
|---|---|
| `m_Applications` (`CApplicationCollection`) | Top-level diagram, execution interval, UI service |
| `…m_RuntimeComponents[]` (`CRuntimeComponent`) | One placed block or application: `m_VariableName`, `m_XCordinate`/`m_YCordinate` (diagram position), `m_ExecutionOrder`, `m_ComponentData` |
| `m_ComponentData` | `CApplicationData` (an application with its own `m_RuntimeComponents`, `m_Menu`, `m_ExecutionInterval`) or `CPrimitiveData` (a library block, `m_TypeName` such as `Or`, `Curve_5p`, `PID`) |
| `…m_ObjectList[]` | The block's pins and objects (`CBacnetSoftpointObject`, setpoints, measurements, alarms, `CBacnetScheduleObject`), each with `m_ObjectIdentifier`, limits, units, multilingual `m_DisplayName` and enum states |
| `m_ReferenceObject` on a pin | **The wire.** It points to the source pin object, either a pin of another block or a physical I/O object |
| `m_Applications.m_ObjectList[]` | Physical I/O (`COuFlexUnivInput`, `COuFlexUnivOutput`, `COuFlexBinOutput`, …) with `m_ChannelName` |
| `m_Applications.m_UIService.m_MainMenu` / `m_LocalMenu`, and `m_Menu` of each application | Panel and web menu tree. `CSVObject` is a menu and `CDisplayItem` a row. `m_ObjectPropertyRef.m_BacnetObject` is the object shown on the row, together with its access and visibility levels. |
| `CBacnetScheduleObject.m_WeeklySchedule` / `m_ExceptionSchedule` | Time programs as they were when the project was uploaded |
| `m_Users`, `m_Password`, `m_FtpPassword`, `m_UIService.m_ServiceCode` | **Credentials. Never print or publish them.** The reader below drops them. |

On the bench unit the reader found:
* 20 applications and 211 blocks of 46 types
* 2 318 pins, with all 674 wires resolved
* 48 physical I/O points
* 987 menu rows
* 2 time programs, both with empty week programs in the project

The block types match the 46 block libraries found in the firmware.

## Reader

[`tools/outool/project.py`](../../../../tools/outool/project.py) uses only the Python standard
library: `lzma` and a small MS-NRBF decoder in
[`tools/outool/nrbf.py`](../../../../tools/outool/nrbf.py). It builds plain data and never creates
.NET types or executes anything from the file.

```sh
python3 -m tools.outool.project tool_data.zip               # counts and block types only
python3 -m tools.outool.project tool_data.zip --json model.json   # full model, keep private
```

The model contains:
* applications and blocks with diagram coordinates and execution order
* pins, with their object IDs and wires
* physical I/O
* menus and time programs

The model contains site labels, so treat the JSON like a backup and keep it out of public
repositories. Offline tests use synthetic files only:
`python3 -m unittest tests.test_ouflex_project`.

The private OpenHVAC Service Pro build has a "Project" view based on this reader. It shows:
* the application tree
* a block diagram drawn from the project coordinates and wires
* pins, I/O, the menu tree and time programs
* the controller's current Present_Value for the visible objects, read through PLATFORM procedure 4

## Limits

* The project is the state at upload time. Values changed later on the panel, such as setpoints
  and time programs, are on the controller and not in `device.dev`. Compare them with live reads.
* The reader covers the NRBF record types present in Ouflex Tool projects. It does not handle
  BinaryFormatter streams without member type information (records 2 and 3).
* The 7z reader handles only the single-file, unencoded-header form described above.
* Writing a modified project and loading it back into the controller is not implemented or tested.
  It would need an NRBF writer and the vendor download sequence, and it changes the application.
  Do it only on a controller disconnected from real loads and with the original project kept
  separately.
