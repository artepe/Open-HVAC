# Ouflex Engineering Studio – compatibility and test results

Test date 14 December 2026. [Use and build](../../../../tools/service_pro/README.md) · [EK1 research](../README.md) · [Connection file columns](../offline/README.md)

## Results in brief

| Function | Result and scope |
|---|---|
| SwiftUI editor, local versions and restore | Work on an M1 Mac. Also tested by hand in the window by renaming a measurement, saving, comparing and restoring. |
| Connection CSV and EK1 log | Verified with synthetic data using Open-HVAC's interpretations. The EK1 structure is site-specific. |
| Simulation, trends and alarms | Starting, values, and an active and a cleared alarm showed in the user interface. The simulation model is experimental. |
| Modbus TCP | Tested with a local server. Mapping and operation of a physical site were not tested. |
| Wine detection and process launch | Wine was found on the Mac. An artificial installation folder and a substitute launcher confirmed the arguments, working directory and environment. |
| OuflexTool 2.13.6 and .flprj | Installation failed with two Wine versions. Use of the actual program, opening of a file and the licence could not be verified. |

## Ouman's release and dependencies

The root page of Ouman's server answered with an empty page. [OuflexTool_2.13.6.exe](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/OuflexTool_2.13.6.exe) was downloaded from [the manufacturer's folder](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/). BA Tool is a different product. The download was 133,217,696 bytes. The local SHA-256 was `06fc2fd208020ea437c950c3674c227c951acb5c7009fd0d2926b9b0f8d87015`. The checksum test of innoextract 1.9 passed. This identifies the download. A reference hash published by the manufacturer, or an Authenticode signature, was not verified.

| Observation | Meaning |
|---|---|
| PE32, Inno Setup 5.5.3 (installer log) | 32-bit Windows installer. Innoextract reports the data format version as 5.5.0. |
| ProjectManager.exe, ApplicationBuilder.exe, ApplicationDebugger.exe | Windows GUI, PE32; the CLR flags 0x3 include the 32BITREQUIRED flag. The .config of every program declares .NET Framework 4.0. The settings of the project manager and the editor also include the legacy V2 activation policy. |
| dotNetFx40_Full_x86_x64.exe | The package includes Microsoft's .NET 4 installer. Wine Mono did not prove a working substitute in this experiment. |
| DeviceFileTransferWrapper.dll, oncrpc.dll, portmap.exe | Native 32-bit Windows components. No supported programming interface was inferred from them. |
| WinSCP, compression libraries, diagram and licensing components | An observation of the package contents. Whether each component is needed for a given use was not tested. |

[Page 3 of Ouman's old brochure](https://ouman.fi/wp-content/uploads/2018/08/Ouflex-Tool-Ounet-j%C3%A4rjestelm%C3%A4esite__brochure__fi.pdf#page=3) mentions 300 MB of disk space, 2 GB of memory, a recommended 1280 × 1024 display, tests on Windows XP, Vista and Windows 7, and a USB key. These are historical details. The release notes shipped with version 2.13.6, dated 14 August 2025, describe removing the HASP driver installation and updating WinSCP and the network licence. No current version-specific Windows support matrix, and no macOS or Wine support from the manufacturer, was found.

[Ouman's product page](https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/) describes training, the licence, a 14-day trial and limited Light use. Follow Ouman's terms of use. Studio does not activate the program or change its licensing.

## Files and interfaces

The following is based on the release histories `fi/webpage/release.htm` and `en-GB/webpage/release.htm` shipped in [the manufacturer's package](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/OuflexTool_2.13.6.exe). They describe the functions of the original program. Not every old feature could be checked in the current user interface.

| Material | Manufacturer's description | Studio |
|---|---|---|
| .flprj | Version 2.11 mentions opening a project from Explorer | Experimental opening through the Wine prefix's file association. The contents are not interpreted. |
| .dev and XML | Device-specific import and editing of description files, version 2.4 | No automatic conversion |
| Object editor CSV | Export in 2.9.2, import declared unsupported. Export fix in 2.11 | Different material from Open-HVAC's nine-column connection CSV |
| Trends | CSV import and export, and image saving, 2.10 | Its own time-series export. Field compatibility with the manufacturer's trends has not been shown. |
| Applications | The [product page](https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/) describes saving to a file or to the user's library | Its own .ohstudio projects. No manufacturer components or project compilation. |

No supported Project Manager command-line options, SDK or agreement on automatic project conversion were found on the public product page, in the brochure or in the package's release notes. This does not rule out other instructions delivered to partners. Project Manager is started without manufacturer-specific options. The file association uses the `start /unix` function described in Wine 11.23's own `wine start /?` help. The user chooses the local file and approves the launch. [Wine's documented way of starting programs](https://wiki.debian.org/Wine) requires a working Wine prefix. The target Windows program must be registered for the file extension.

## Wine experiments

MacBook Air M1, arm64, macOS 27.2 (26B5091g). Rosetta 2 was installed with the user's permission. The SHA-256 hashes of the x86_64 packages of [WineHQ's macOS builds](https://github.com/Gcenx/macOS_Wine_builds) were compared with the release notes. Each got its own Wine prefix.

| Test | Observation |
|---|---|
| [Wine Devel 11.23](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.23), Wine Mono 11.3.0 | Wine started and `wine cmd /c ver` answered. Installation ended twice with code 41 before files were installed. Wine logged c0000005 and c0000029 exceptions and a stack limit error. |
| [Wine Stable 11.0](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.0_1), Wine Mono 10.4.1 | Installation ended with code 41 at the same point. |
| ProjectManager.exe from a separate local test extraction | On 11.23 the process used one core and showed no window in about a minute. The experiment was stopped. A Mono interpreter attempt did not open the user interface either. On 11.0 Mono reported a native crash and the exit code was 3. |

The test extraction is not equivalent to a successful Windows installation. The observations do not identify a root cause. These results cannot promise working use under Wine. The program was not modified. The installer and its contents were not included in Studio. No physical controller was used.

## Reproducible checks

Run the commands from the repository root using a local app built as described above.

```sh
tools/service_pro/test_studio.sh "dist/Studio.app"
runtime="dist/Studio.app/Contents/Resources/Python/bin/python3.12"
"$runtime" -B -m unittest discover -s tests
"$runtime" -B -m unittest discover -s docs/ouman/bench
```

- The 49 tests of the Ouflex part passed. They are included in the 63 passing tests of the whole `tests` folder. Four separate bench tests passed.
- The Swift tests verified the graph, cycle rejection, missing inputs, simulation, version comparison, backup, restore, Wine calls with a test program and event recording.
- In an end-to-end test, Swift called the Python bundled in the app. A local server received one FC03 read and returned −12.3. Switching to simulation produced no further traffic. In Python's separate tests all four read functions were tried, and wrong functions were rejected before connecting.
- Both macOS windows were inspected. The [diagram image](graph.png) and the [trend image](trend.png) come from a synthetic example. The app's local signature passed `codesign --verify --deep --strict`. The build is a local development version and was not notarized by Apple.
