# Install Open-HVAC step by step

To try Open-HVAC without hardware, [download Service-Desk.html](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/Service-Desk.html) and open it locally. All devices in the demo are simulated. For a real connection, first check your controller model, firmware and connection type.

## 1. Choose what you want to install

| What you want | Start here |
| --- | --- |
| Edit and simulate Ouflex code or use the Advanced service tools | [Advanced 1.2.0 installation](ADVANCED.md) · [Suomeksi](ADVANCED_FI.md) |
| Use Open HVAC in Home Assistant 2026.11 or later | [Install from Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration) · [Setup](HOME_ASSISTANT.md#marketplace) |
| Install manually or get the illustrated PDF guides | [Home Assistant 1.1.1 preview ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-home-assistant-1.1.1.zip) |
| Compare saved Thermia, Daikin or Fidelix records | [Offline Service Desk ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-service-desk-1.1.1.zip) · [Guide](SERVICE_DESK.md) |
| Review saved Fidelix data | [Run the offline example](../tools/fidelix/README.md#try-it) |
| See heating data in Home Assistant with a released profile | [Download the Home Assistant integration ZIP](https://github.com/artepe/Open-HVAC/releases/download/home-assistant-v1.0.1/open-hvac-home-assistant-1.0.1.zip) |
| Try the EH-203 heating display on your computer, even without a controller | [Download the EH-203 browser panel ZIP](https://github.com/artepe/Open-HVAC/releases/download/eh203-panel-v0.3.0/open-hvac-eh203-panel-0.3.0.zip) |
| Read a controller with a command-line tool | [Choose a controller-specific download](#controller-specific-downloads) |
| Use the service or engineering application on macOS | [Service Pro and Studio guide](../tools/service_pro/README.md) |

A ZIP is a compressed folder. Download it, extract it using your computer's file manager and open the extracted folder. The 1.1.1 preview was exercised with simulated devices. See [all releases](https://github.com/artepe/Open-HVAC/releases) for newer packages.

## 2. Install in Home Assistant

**Marketplace** is the simplest installation on Home Assistant 2026.11 or later. [Follow the four steps](HOME_ASSISTANT.md#marketplace) to add the repository, install, restart and configure. You can skip the ZIP instructions below.

### Manual installation from a ZIP

**You need:** an existing running Home Assistant installation, access to its configuration files and a controller supported by one of the [connection profiles](HOME_ASSISTANT.md#select-a-connection). If you are new to Home Assistant itself, start with the [Home Assistant installation guide](https://www.home-assistant.io/installation/).

For Lämpöässä 203GT, [build from source](HOME_ASSISTANT.md#build-from-source), extract that ZIP and continue at step 2. Choose the [read-only 203GT profile](HOME_ASSISTANT.md#lampoassa-203gt).

1. Download the [1.1.1 preview ZIP](https://github.com/artepe/Open-HVAC/releases/download/service-desk-v1.1.1/open-hvac-home-assistant-1.1.1.zip) for its 17 profiles or choose the [earlier package](https://github.com/artepe/Open-HVAC/releases/tag/home-assistant-v1.0.1). Extract the ZIP. Both include the required drivers and illustrated PDF guides.
2. In the extracted folder, open `guides/Open-HVAC-Installation.pdf` and select the sheet for your model and connection. Identify the controller using the model name and firmware version shown on its display.
3. Open Home Assistant's configuration folder using your existing file manager, such as a configured Samba share or the Studio Code Server add-on. Create `custom_components` inside the configuration directory if needed.
4. Copy the complete `open_hvac` folder from the extracted `custom_components` directory into Home Assistant's `custom_components` directory. When finished, the following files should exist (shown for a system with `/config` as its configuration folder):

   ```text
   /config/custom_components/open_hvac/manifest.json
   /config/custom_components/open_hvac/drivers/ouman_203.py
   ```

5. Restart Home Assistant through its settings. Wait until it is accessible again.
6. Go to **Settings → Devices & services → Add integration**. Search for **Open HVAC** and select it.
7. Choose the exact model and connection type, then enter the requested connection information from your own device. For a USB connection, use the device path visible inside Home Assistant. For a network connection, use the address and port of your own controller or adapter.
8. Open the new device in Home Assistant and compare two updates with the controller's own display. Leave monitoring enabled while you become familiar with the system.

If **Open HVAC** does not appear, check that the two files in step 4 exist and that Home Assistant restarted successfully. If connection setup fails, check the [troubleshooting instructions](HOME_ASSISTANT.md#troubleshooting).

Read the detailed [Home Assistant integration guide](HOME_ASSISTANT.md) before enabling any optional setpoint controls. Existing MODBUS-200 adapters have a documented automatic alarm acknowledgement behavior, covered in the guide.

## Check a package or installed integration

Packages built from `main` after 1.1.1 include `check_package.py`. Open a terminal in the extracted folder containing `BUILD.json` and use Python 3.10 or later. Use packages from a trusted source. The checker compares files to the included manifest and cannot authenticate the publisher.

```sh
python3 -I -S check_package.py
python3 -I -S check_package.py --installed /config/custom_components/open_hvac
```

The second command is optional. Run it where the installed files are visible, replacing the example path with the actual integration directory. For the standalone integrations use the matching `ouman_eh800` or `ouman_ouflex` package and folder.

The first check covers all files listed in the package manifest. The installation check compares only the integration subtree and also counts leftover code. It ignores Python caches and unrelated notes. It prints counts and never modifies files, starts Home Assistant or connects to a controller. Exit codes are 0 for a match, 1 for differences and 2 for an invalid manifest or directory selection.

If the package already differs, extract a fresh copy. If only the installation differs, check that you selected the same build and copied the entire integration including its drivers. Back up any local changes before replacing files.

## 3. Try the EH-203 browser display without hardware

The demo generates example heating data inside your computer. It is a useful first step before connecting a serial cable.

1. Install [Python 3.10 or later](https://www.python.org/downloads/) if you do not already have it. On Windows, use the installer option that enables the Python launcher or adds Python to PATH.
2. Download and extract the [EH-203 panel ZIP](https://github.com/artepe/Open-HVAC/releases/download/eh203-panel-v0.3.0/open-hvac-eh203-panel-0.3.0.zip).
3. Open a terminal in the extracted folder. On Windows, open the folder in File Explorer, right-click the background and choose **Open in Terminal**, if available. On macOS or Linux, open Terminal and change to the extracted folder.
4. Run the commands for your system, one line at a time. These create an isolated Python environment and launch the sample display.

   **Windows (PowerShell)**

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install pyserial==3.5
   .\.venv\Scripts\python.exe -m tools.eh203_panel --demo --open
   ```

   **macOS or Linux**

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install pyserial==3.5
   .venv/bin/python -m tools.eh203_panel --demo --open
   ```

5. The display opens in Finnish. Select **English panel** in the footer for the previous English view. If necessary, enter `http://127.0.0.1:8723/` in your browser. Press Ctrl+C in the terminal when you want to stop the demo.

If a command fails, check your Python version and confirm the extracted folder contains `tools/eh203_panel`. Remove personal paths and addresses before sharing an error.

For a real EH-203, use a correctly wired native RS-232 adapter and the [panel connection guide](https://github.com/artepe/Open-HVAC/tree/main/tools/eh203_panel#connect-a-controller). Live changes are enabled by default. Add `--read-only` for monitoring only.

For [phone access](../tools/eh203_panel/README.md#phone-access) on a Mac, add `--wifi`.
Anyone on the same subnet can use enabled writes during this one-hour share.
Only use a trusted network. The connection is unencrypted and has no password.

## Controller-specific downloads

For Home Assistant, use the integration ZIP in step 2. These separate packages are intended for their specific controller tools, or for existing standalone integrations, which have a [guide for moving to Open HVAC](MOVE_TO_OPEN_HVAC.md). Choose based on your model, its firmware and your hardware connection, then read the README inside the downloaded archive.

| Controller or purpose | Release |
| --- | --- |
| EH-800 / EH-800B standalone integration | [EH-800B](https://github.com/artepe/Open-HVAC/releases/tag/eh800b-v1.0.1) |
| Ouflex standalone integration and RPC client | [Ouflex](https://github.com/artepe/Open-HVAC/releases/tag/ouflex-v1.0.1) |
| C203 1.5.4 | [C203](https://github.com/artepe/Open-HVAC/releases/tag/c203-v1.0.1) |
| S203 16M | [S203](https://github.com/artepe/Open-HVAC/releases/tag/s203-v1.0.1) |
| EH-201/V native RS-232 | [EH-201/V](https://github.com/artepe/Open-HVAC/releases/tag/eh201v-v1.0.1) |
| EH-203 native RS-232 reader (experimental) | [EH-203 reader](https://github.com/artepe/Open-HVAC/releases/tag/eh203-native-v0.1.0) |
| EH-20x and 203 family Modbus setpoints | [Modbus 203](https://github.com/artepe/Open-HVAC/releases/tag/modbus-203-v1.0.1) |
| NIBE F1355 with NibeGW (experimental) | [NIBE F1355](https://github.com/artepe/Open-HVAC/releases/tag/nibe-f1355-v0.1.0-alpha.2) |
| NIBE F1345 | [macOS Service Pro setup](../tools/service_pro/nibe/README.md) |
| Thermia Mega | [Recorder and simulated pump](../tools/thermia/README.md) |

On the release page, expand **Assets** and select the named `open-hvac-...zip` package for your controller. Open the instructions inside it. If you cannot identify the correct package, ask AI for help using the [optional help prompt](#if-you-need-help-use-ai).

## If you need help, use AI

**If you are unsure what to do, ask an AI assistant to help you install Open-HVAC.** ChatGPT, Codex or a similar tool can explain each step for your own computer, interpret an error message and help you identify the right download. Keep this guide open, so the assistant can check its advice against the actual project.

Copy this prompt into your AI assistant and fill in what you know. It is fine to leave items blank.

> I want to install Open-HVAC from https://github.com/artepe/Open-HVAC. I am a beginner. Read the Getting Started guide at https://github.com/artepe/Open-HVAC/blob/main/docs/GETTING_STARTED.md and the instructions for my exact controller. My model is [model], firmware is [version], my computer or Home Assistant system is [system], and my connection is [USB, RS-232, RS-485, Ethernet, or unknown]. I want [monitoring, browser display, or Home Assistant]. Ask me for missing details. Guide me one step at a time in my language. Give me the exact official download or command for my system, explain where to click and wait for me to confirm each step works. Start with monitoring. Help me understand any error I share.

You can also show the assistant a photo of the model label or a screenshot of the installation error. Cover serial numbers, passwords and other private details. For terminal wiring, check the controller manufacturer's diagram and use a qualified installer. Ask AI to explain the instructions if you are uncertain.

## Where to go next

- [Home Assistant connection profiles and troubleshooting](HOME_ASSISTANT.md)
- [EH-203 browser display instructions](../tools/eh203_panel/README.md)
- [Developer installation and testing](../README.md#developer-quick-start)
