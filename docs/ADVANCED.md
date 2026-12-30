# Open-HVAC Advanced

**[Suomenkielinen asennusohje](ADVANCED_FI.md)** · [Standard Marketplace edition](HOME_ASSISTANT.md#marketplace) · [Download Advanced 1.2.0](https://github.com/artepe/Open-HVAC/releases/tag/advanced-v1.2.0)

This experimental distribution combines a manually installed Home Assistant integration, a local Ouflex editor and the project’s controller-specific service tools. Install just the part you need. **18 Home Assistant connection profiles in source, 12 with optional controls.** The 1.2.0 ZIP has 17 profiles. The desktop tools have separate permissions. There is no global write switch.

| Task | Where to start |
| --- | --- |
| Design, edit, simulate or compile a legacy Ouflex application | [Ouflex Studio](#ouflex-studio) |
| Use a dashboard with live Ouman, NIBE and Airfi readings | [Home Assistant](#home-assistant) |
| Select a documented setting for a service visit | [Controller guide](#controller-guide) |
| Review saved records without hardware | Open `Service-Desk.html` from the extracted folder |

## Install on your computer

1. Download **open-hvac-advanced-1.2.0.zip** from the release assets or [build from source](HOME_ASSISTANT.md#build-from-source) with `advanced` as the build target for 1.3.0. The automatically generated source archive lacks the bundled drivers. Extract the named ZIP into a new directory. Keep the whole directory together.
2. Install Python 3.10 or later. Open Terminal in the extracted folder that contains `advanced.py`, `check_package.py` and `BUILD.json`. On macOS or Linux run the following. Use a private folder for project files, original values and logs.

   ```sh
   python3 -I -S check_package.py
   python3 -m venv .venv
   .venv/bin/python -m pip install pyserial==3.5
   .venv/bin/python advanced.py list
   .venv/bin/python advanced.py studio
   ```

   Windows PowerShell for offline work and supported network tools:

   ```powershell
   py -3 -I -S check_package.py
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install pyserial==3.5
   .\.venv\Scripts\python.exe advanced.py list
   .\.venv\Scripts\python.exe advanced.py studio
   ```

3. The file check should say the package matches its manifest. It checks consistency. Verify the publisher and release checksum separately. Studio works with just the standard library. The serial tools require pyserial. The remaining commands use `python` to mean the interpreter in that virtual environment. On macOS or Linux use `source .venv/bin/activate` in each terminal, or substitute `.venv/bin/python`.
4. Keep the Studio terminal open. Stop it with **Ctrl+C**. For a first test, do not connect a controller.

## Ouflex Studio

**Start** with `python advanced.py studio`. A local page opens on the loopback interface. If the browser stays closed, open the exact local link printed in the terminal. Keep it private. The example uses 5 groups, 76 blocks, 60 settings, 6 alarms, 2 schedules and 7 pages.

1. Choose **Example**. Compare the simulated targets and supplies of both heating circuits. The third circuit is domestic hot water. All outputs are internal.
2. In **Settings**, search for `L1Out1`. Change the example value, choose the outdoor temperature and duration, then **Run trial**. Changing an input invalidates the previous result. **Export CSV** saves the plotted points.
3. **Blocks** lists the groups, pins and connections. **Registers** shows the generated simulation map. These addresses belong to the design only. Never copy them into the map of a running controller.
4. Open **Code** to edit the schema 3 JSON, including blocks, alarms, schedules and pages. Run the trial to validate it. Use **Save design** for a local copy. **Open JSON** loads a previous design. The editor keeps no server-side project archive. A design outside the three-circuit model uses fixed simulated inputs.
5. For repeatable tests, run the following from the package root.

```sh
DESIGN=docs/ouman/ouflex/compiler/three-circuits.json
python advanced.py ouflex check "$DESIGN"
python advanced.py ouflex run "$DESIGN" --seconds 60 --every 10 --set Outdoor=-10 --show L1Setpoint
python advanced.py plant "$DESIGN" --outdoor -10 --minutes 5
python advanced.py compiler simulate docs/ouman/ouflex/compiler/internal-sum.json
```

For offline compilation, set `BACKUP` to a private matching Device directory, `LIBRARIES` to the matching library and language source, and `OUTPUT` to a new private folder. Use the same legacy controller profile for both inputs.

```sh
umask 077
python advanced.py ouflex compile "$DESIGN" "$BACKUP" "$OUTPUT" --libraries "$LIBRARIES" --words "$LIBRARIES" --language en
```

See the [application format](ouman/ouflex/compiler/APPLICATION.md) and [ClockSum](ouman/ouflex/compiler/CLOCK.md). Compiled files can contain private device settings. Never publish them. The compiler rejects enabled physical channels. It targets the legacy bench profile. Advanced contains no production loader, vendor library, private backup or Ouflex A application download tool. One earlier [bench experiment](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/ouflex/compiler/BENCH.md) caused a controller restart. Use the appropriate manufacturer engineering tools for production deployment.

## Home Assistant

1. Use Home Assistant 2026.11 or later for this preview. Make a [full backup](https://www.home-assistant.io/common-tasks/general/#backups), download it and save a copy of the current integration directory outside `custom_components`. Document existing permissions and turn off write automations before switching.
2. **Choose one edition.** Both use domain `open_hvac`. A Marketplace update can overwrite this manual build. Disable automatic updates for that repository before switching. Keep your configuration entries. Avoid duplicate connections or parallel serial tools.
3. With a file manager connected to the Home Assistant configuration directory, replace just `custom_components/open_hvac` with the complete folder from the extracted Advanced ZIP. Avoid merging two releases. Confirm the paths `/config/custom_components/open_hvac/manifest.json` and `/config/custom_components/open_hvac/drivers/serial_controls.py`. Leave `tools`, `modules` and `advanced.py` on your computer.
4. If the installed directory is accessible from your computer, compare it with `python -I -S check_package.py --installed /path/to/custom_components/open_hvac`. Restart Home Assistant. Reuse existing entries when upgrading. In a 1.3.0 build, check [USB discovery](HOME_ASSISTANT.md#usb-discovery) under **Settings → Devices & services** for EH-800, EH-800B, C203 and S203. Confirm a discovered unit for monitoring, or choose **Add integration → Open HVAC** for manual setup.
5. Select the [exact profile](HOME_ASSISTANT.md#select-a-connection). Use the host and unit ID shown by your controller, or a serial path visible to Home Assistant. See `guides/Open-HVAC-Installation.pdf` in the ZIP for the physical connections. Check the board-specific manufacturer diagram before wiring.
6. Start with monitoring. New entries default to controls off. Existing permissions may remain active. Compare at least two fresh readings with the panel. For a **MODBUS-200**, verify independent alarm delivery before connecting. The card can acknowledge alarms automatically and silence the local alarm even when reading. [Ouman manual, page 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7).
7. To enable supported controls, open **Configure**, check model, firmware, circuit and address, select a setting and enter the current panel value. Confirm the identity and enable changes. The value must match a fresh reading. An inactive circuit, invalid reading or mismatched USB identity prevents a serial change. C203 RTU cannot identify the model automatically. Verify 1.5.4 and the unit ID on the panel first.
8. As an administrator, open **Open HVAC** in the sidebar. Set a baseline in [Service Desk](SERVICE_DESK.md), review a single change, apply once and compare immediate readback, the next reading and the physical panel. A successful readback alone cannot demonstrate physical operation. Home Assistant entity actions are separate from the Service Desk preview.
9. After service, disable changes under **Configure**. To return to the standard edition, disable writes, replace the whole integration directory with the previous copy or reinstall the Marketplace release and restart. Recheck permissions before restarting automations. Use the full backup if configuration recovery is necessary. A Home Assistant restore cannot restore controller settings.

## Controller guide

Use one tool at a time for each bus, port and controller. Stop Home Assistant polling before a desktop tool takes over a serial device. Record the current setting, check the installed application and use only values approved for the site. Uppercase arguments such as `HOST`, `PORT` and `CURRENT` below are placeholders. A command containing `set`, `--apply` or `--confirm` may write immediately. Never repeat a command after an uncertain result. Verify the actual state on the controller first.

### Ouman and Ouflex

| Profile | Available path |
| --- | --- |
| EH-800 / EH-800B Mini USB | 15 L1 settings in Home Assistant. Advanced also reads the EH-800B 3.1.3 heating catalogue on macOS. [USB guide](EH800B_USB.md) |
| A203 2.0.2, C203 / S203 3.0.10 TCP | H1 and H2 room targets in Home Assistant |
| EH-201/V, EH-201/L, EH-203 with MODBUS-200 | Respectively hot water, H1 or three targets after identity checks. Native EH-201/V RS-232 is monitoring only. |
| C203 1.5.4 Mini USB or RTU and S203 16M 3.0.10 Mini USB | **Advanced** adds H1 and H2 room targets in Home Assistant. Documented range 5–50 °C, step 0.1 °C. These are protocol limits, not recommended temperatures. |
| Original Ouflex | Import the correct application map in Home Assistant. Only documented bounded numbers, switches and selections are eligible. |
| [Ouflex A](ouman/ouflex/ouflex-a.md) | Home Assistant monitors a pasted map. The separate experimental desktop tool below requires a checked application identifier and a site review for each setting. |
| Lämpöässä 203GT | Experimental monitoring over RS-232 in the 1.3.0 Home Assistant source build. No controls. [Setup and uncertainties](HOME_ASSISTANT.md#lampoassa-203gt). |
| EH-203 native RS-232 | Home Assistant monitoring. Use `python advanced.py eh203 --demo --open`, then `python advanced.py eh203 --port PORT --open` for monitoring. Add `--allow-writes` only for an authorized visit. [21 guarded settings](../tools/eh203_panel/README.md#changing-settings). No relay schedule or DHW boost writes. |

### EH-800B service settings

For offline curve editing, weekly files, C99 export and trend replay, see [EH-800B L1 projects](../tools/eh800/README.md). The separate `eh800-display` command edits local B2 copies, previews the original font and compares language entries. Use `eh800-verify` to check a local 33-file USB export byte for byte and `eh800-pi` for read-only observation. A write to manual position 92 can cause delayed valve motion even after restoring the setting.

Connect one EH-800B 3.1.3 Mini USB port on macOS. Identify `PORT` with `python -m serial.tools.list_ports -v`. These commands connect to the device, including `list`. Choose a heating property from that list. Depending on the controller, it can also include room, setback, away and supply settings on L1 and L2. Use whole **raw integers**. Check the [protocol and scaling](EH800B_USB_PROTOCOL.md#properties) before using any value. The tool checks both the catalogue and live range. Each change writes to flash. Never schedule repeated writes.

```sh
python advanced.py eh800 list --port PORT
python advanced.py eh800 read PROPERTY --port PORT
python advanced.py eh800 set PROPERTY --port PORT --expect CURRENT_RAW --value NEW_RAW --confirm EH-800B-3.1.3
```

### C203 and S203 service settings

For C203 1.5.4, download both original [RTU](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/C203_1.5.4_RTU.xml) and [Ounet](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/C203_1.5.4_Ounet_en-GB.xml) XML files into the same private `MAPS` folder. Keep their published names. Advanced checks both source hashes. The inspected maps expose 360 C203 and 302 S203 candidate settings. Availability varies by application and circuit. Use the [C203 USB guide](../tools/service_pro/c203/USB.md), [RTU guide](../tools/service_pro/c203/README.md) and [S203 guide](../tools/service_pro/s203/USB.md).

```sh
python -m serial.tools.list_ports -v
python advanced.py c203 list --maps MAPS --find Room
python advanced.py c203 read ADDRESS --maps MAPS --port PORT
python advanced.py s203 list --find Room
python advanced.py s203 read OBJECT
```

Use the C203 document address or S203 object number returned by the list. S203 requires one matching Mini USB device on macOS. For C203 RTU on macOS append `--rtu-unit UNIT` to the C203 commands. Without that flag they use Mini USB. The following commands each change a single mapped setting, using its current engineering value.

```sh
python advanced.py c203 set ADDRESS --maps MAPS --port PORT --expect CURRENT --value NEW --confirm C203-1.5.4
python advanced.py s203 set OBJECT --expect CURRENT --value NEW --confirm S203-16M-3.0.10
```

### Reviewed Ouflex application points

Use `python advanced.py points list MAP.json` to inspect an existing site map offline. The normalized digest identifies its contents. Only an authorized, independently verified application map and matching policy are suitable for live use. **A digest binds the files to each other. It does not authenticate the reviewer.** The policy uses `map_sha256`, the map's exact `identity`, `application_guard` with `key` and integer `value`, and a `points` object keyed by setting. Each approval requires `documentation`, `reviewed_by` and `physically_verified: true` based on actual commissioning evidence. Keep this information private.

The controller must return Ouman, the specific model and exact firmware via FC43. A documented read-only application ID point must be present in the map with `metadata.operation` equal to `application_id`. Only bounded RW holding settings with a source, `metadata.operation` equal to `value` and explicit `metadata.write_authorized` qualify. Overlaps, imported-only permissions, manual overrides, alarms, schedules and unapproved points are excluded. If these conditions cannot be established, use monitoring. This path was tested with simulated replies.

```sh
python advanced.py points read MAP.json --policy POLICY.json --host HOST --unit UNIT --key KEY
python advanced.py points set MAP.json --policy POLICY.json --host HOST --unit UNIT --key KEY --expect CURRENT --value NEW --confirm "APPLICATION" --journal PRIVATE_LOG.jsonl
```

### Mango R290 through Home Assistant

This desktop client needs an existing Mango Adaptive or Mango Tuya Local installation with matching entities. It talks to the [Home Assistant REST API](https://contributors.home-assistant.io/core/internals/rest-api/). Use the server's HTTPS origin as `HA_URL`. Plain HTTP is limited to loopback. In your Home Assistant profile under **Security**, create a dedicated long-lived access token, enter it only at the terminal's hidden prompt and revoke it after the visit. The client keeps the token in memory for one command.

```sh
python advanced.py mango list HA_URL
python advanced.py mango read HA_URL ENTITY
python advanced.py mango set HA_URL ENTITY --expect CURRENT --value NEW --journal PRIVATE_LOG.jsonl --confirm Mango-R290
```

Choose a supported `mango_adaptive_` number, switch (`on` or `off`) or listed selection. Quote options containing spaces. For `number.mango_tuya_local_*_raw` the list includes monitoring entries. The writer accepts only connected group 0 user parameters with a parameter ID, limits and a newer device report for confirmation. Use whole raw units. Protection groups and button actions are excluded. Verify the pump independently. A matching Home Assistant state for an adaptive control only confirms its software state.

### Airfi, NIBE, Thermia and recorded visits

- **[Airfi Model 60](../tools/airfi/README.md)**. Read with `python advanced.py airfi HOST --unit UNIT`. Home Assistant offers levels 1–5. The desktop tool supports `--set fan_level --expected CURRENT --value NEW --confirm`. Commissioning also supports ten stored motor percentages using `supply_1` through `supply_5` or `extract_1` through `extract_5` with `--backup NEW_PRIVATE_FILE`. Follow the measured balancing plan. Never change presets to clear a fault.
- **[NIBE F1345](../tools/service_pro/nibe/README.md)**. On macOS download the [nibe 2.25.0](https://pypi.org/project/nibe/2.25.0/) wheel with `python -m pip download --only-binary=:all: --no-deps nibe==2.25.0 -d PRIVATE_DIRECTORY`. Use the full wheel path as `WHEEL`. Run `python advanced.py f1345 list --wheel WHEEL --find Room`. The pinned table has 521 bounded candidates. Connect the EMMY COM cable, wait at least six minutes and run `python advanced.py f1345 read REGISTER --wheel WHEEL`. A single authorized change uses `python advanced.py f1345 set REGISTER --wheel WHEEL --expect CURRENT --value NEW --confirm F1345`. The session holder stays open until the USB cable is disconnected. Do not start a second holder.
- **[NIBE S1255 / F1355](../tools/nibe_wifi/README.md)**. Run `python advanced.py nibe`. Try the demo, then choose the matching local connection. For [F1355 NibeGW](../modules/nibe-f1355/README.md#changing-settings-experimental), review the 20 allowed settings with `python advanced.py f1355 --list`. Preview one using `--gateway HOST --register REGISTER --expect CURRENT --value NEW`. Only `--apply --audit NEW_PRIVATE_FILE` commits it. The two NIBE Home Assistant feeds remain telemetry only.
- **[Thermia Mega](../tools/thermia/README.md#change-a-setting-experimental)**. Run `python advanced.py thermia settings HOST`. The experimental Genesis 12 writer exposes 11 settings. `python advanced.py thermia set HOST KEY NEW --expect CURRENT --journal PRIVATE_LOG.jsonl` sends one change. Do not run that command as a preview.
- **[Daikin EWYE-CZ](../tools/daikin/README.md)** and **[Fidelix FX-3000-C](../tools/fidelix/README.md)**. Run `python advanced.py daikin --demo --csv demo.ewye.csv`, `python advanced.py fidelix --demo` or `python advanced.py desk --example --out Recorded-Visit.html`. Daikin records readings and Fidelix uses saved data. Neither has a verified setting writer.

## Troubleshooting

- If a module is missing, verify the extracted folder, the active interpreter and the complete ZIP. If a link opens the wrong edition, check the integration directory and `manifest.json`.
- If the editor shows an error, fix the indicated field in **Code** and rerun. Missing vendor inputs affect local compilation only.
- If a control is unavailable, check exact firmware, profile, circuit state, map, permissions and fresh data. Never substitute the address from a related model. Keep private maps, reports, design files and logs out of GitHub. Console journals for C203, S203 and F1345 are under `~/.openhvac/advanced`.
- For a failed readback, stop, inspect the controller and review the log. Restore only a verified original value through the supported tool after reconciling the current state.
