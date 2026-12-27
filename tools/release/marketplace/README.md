# Open HVAC for Home Assistant

Local monitoring and control of Ouman heating controllers and NIBE F1345 and F1355 heat pumps, over USB, Modbus or the controller's own serial port. No cloud service is involved.

<!-- ha-marketplace:exclude-start -->

This repository only holds the finished integration, so that the Marketplace of Home Assistant can install and update it. It is built from [Open-HVAC](https://github.com/artepe/Open-HVAC), where the source, guides, tests and issues are. Changes made here are overwritten by the next release.

## Install

[![Open your Home Assistant and Open HVAC in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-home-assistant&category=integration)

1. Select the button above. You can also open **Settings → Marketplace → Add from link** in Home Assistant and paste `https://github.com/artepe/open-hvac-home-assistant`.
2. Connect your GitHub account if Home Assistant asks for it. Open HVAC is not in the catalog of the Marketplace, so adding and updating it need the connection.
3. Select **Install**.

The Marketplace is part of Home Assistant 2026.11 and later. In versions 2026.3 to 2026.10, install [HACS](https://hacs.xyz) first. The same button opens it. Then restart Home Assistant after the download.

<!-- ha-marketplace:exclude-end -->

## Set up

1. Open **Settings → Devices & services → Add integration** and choose **Open HVAC**.
2. Pick your exact controller and connection. Compare the first readings with the controller's own panel.

If you copied `custom_components/open_hvac` by hand earlier, the Marketplace replaces that folder. Your entries and entities stay. Restart Home Assistant afterwards.

## Supported controllers

| Controller | Connection |
| --- | --- |
| Ouman EH-800B, EH-800 | Service Mini USB |
| Ouman Ouflex, Ouflex A | Modbus TCP |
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

Open HVAC is an independent project. It is not affiliated with or endorsed by Ouman Oy or NIBE.

## License

The [Open-HVAC Noncommercial License 1.0](LICENSE) allows noncommercial use and free sharing. You may not sell the software or charge for access, and that includes paid installations.
