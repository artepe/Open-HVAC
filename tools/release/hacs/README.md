# Open HVAC for Home Assistant

Monitor Ouman, Airfi and NIBE equipment locally. Supported Ouman settings and the Airfi fan level have optional controls. NIBE connections receive telemetry only.

Administrators can open [Service Desk](https://github.com/artepe/Open-HVAC/blob/main/docs/SERVICE_DESK.md) from the Home Assistant sidebar to compare readings and review a setting before applying it.

This repository only holds the finished integration, so that [HACS](https://hacs.xyz) can install and update it. It is built from [Open-HVAC](https://github.com/artepe/Open-HVAC), where the source, guides, tests and issues are. Changes made here are overwritten by the next release.

## Install

You need Home Assistant 2026.3 or later with HACS.

1. In Home Assistant, open **HACS**, then the menu in the top corner and **Custom repositories**.
2. Add `https://github.com/artepe/open-hvac-home-assistant` with the type **Integration**.
3. Search for **Open HVAC** in HACS, download it and restart Home Assistant.
4. Open **Settings → Devices & services → Add integration** and choose **Open HVAC**.
5. Pick your exact controller and connection. Compare the first readings with the controller's own panel.

If you copied `custom_components/open_hvac` by hand earlier, HACS replaces that folder. Your entries and entities stay.

## Supported controllers

| Controller | Connection |
| --- | --- |
| Ouman EH-800B, EH-800 | Service Mini USB |
| Ouman Ouflex | Modbus TCP |
| Ouman Ouflex A | Modbus TCP monitoring with a pasted map |
| Airfi Model 60 | Modbus TCP monitoring and optional fan level |
| Ouman C203, S203 | Mini USB, Modbus RTU or Modbus TCP, depending on the version |
| Ouman A203 | Modbus TCP |
| Ouman EH-201, EH-203 | Native RS-232, or a MODBUS-200 card |
| NIBE F1345 | USB service port through a Mac |
| NIBE F1355 | NibeGW |

The [Home Assistant guide](https://github.com/artepe/Open-HVAC/blob/main/docs/HOME_ASSISTANT.md) lists the exact versions, what each connection reads and which settings can be changed.

## Before you change settings

These controllers run real heating systems. Only monitor until the readings match the panel. Changes to settings are allowed only after a value from the controller's own panel has matched a fresh reading. Most controllers save a change at once and there is no undo, so write down the current value first.

A MODBUS-200 card acknowledges alarms by itself and can silence the controller's own buzzer, also when you only monitor. Make sure that alarms reach you in some other way.

## Help

Report problems and tested controllers in [Open-HVAC issues](https://github.com/artepe/Open-HVAC/issues). Leave out serial numbers, addresses and site names.

Open HVAC is an independent project. It is not affiliated with or endorsed by Ouman Oy, NIBE or Airfi.

## License

Open HVAC is available under the [MIT License](LICENSE).
