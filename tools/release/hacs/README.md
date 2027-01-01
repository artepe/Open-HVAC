# Open HVAC for Home Assistant

Check Ouman heating, Airfi ventilation, Lämpöässä and NIBE heat pumps together. Open HVAC reads equipment over your local network or a serial connection. Choose from **18 connection profiles** and review changes in **Service Desk**, the administrator panel in the Home Assistant sidebar.

<!-- ha-marketplace:exclude-start -->
[![Open Open HVAC in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration)

On **Home Assistant 2026.11 or later**, open the link as an administrator. If prompted, connect GitHub and add the repository. Choose **Install**. You can also use **Settings → Marketplace → Add from link** with `https://github.com/artepe/open-hvac-marketplace` and choose **Integration**.
<!-- ha-marketplace:exclude-end -->

![Service Desk showing four simulated devices, a temperature trend and before-and-after readings](https://raw.githubusercontent.com/artepe/Open-HVAC/main/docs/service-desk.png)

## Find your equipment

| Controller | Connection | Optional controls |
| --- | --- | --- |
| Ouman EH-800 / EH-800B | Mini USB | L1 settings |
| Ouman Ouflex | Modbus TCP with a point map | Supported writable points |
| Ouman Ouflex A | Modbus TCP with a pasted application map | Monitoring only |
| Ouman A203, C203, S203 | Modbus TCP, or Mini USB / Modbus RTU on selected models | Room targets on supported TCP profiles |
| Ouman EH-201 / EH-203 | Native RS-232 or MODBUS-200 with a gateway | Supported targets with MODBUS-200 only |
| Lämpöässä 203GT | Native RS-232, model 203T, version byte 47 | Experimental monitoring only. Heater state is unverified and disabled by default. |
| Airfi Model 60 | Modbus TCP | Fan level |
| NIBE F1345 / F1355 | Service Pro relay on a Mac / NibeGW | Telemetry only |

Check the [exact model, firmware and connection](https://github.com/artepe/Open-HVAC/blob/main/docs/HOME_ASSISTANT.md#select-a-connection) before installing. The image shows a simulated visit. The [offline tools for saved Thermia, Daikin and Fidelix records](https://github.com/artepe/Open-HVAC/blob/main/docs/SERVICE_DESK.md#open-saved-field-records) are separate downloads.

**MODBUS-200 users** should verify independent alarm delivery before connecting. The card can acknowledge alarms and silence the controller's buzzer even during monitoring. [Manufacturer reference and details](https://github.com/artepe/Open-HVAC/blob/main/docs/HOME_ASSISTANT.md#ouman)

## After installation

**USB discovery.** Connect the controller to the Home Assistant host, restart Home Assistant and check **Settings → Devices & services**. Confirm an EH-800, EH-800B, C203 1.5.4 or S203 16M 3.0.10 to start monitoring. Keep existing entries. [USB discovery, reconnection and troubleshooting](https://github.com/artepe/Open-HVAC/blob/main/docs/HOME_ASSISTANT.md#usb-discovery)

**Manual setup**

1. Restart Home Assistant. [Add Open HVAC](https://my.home-assistant.io/redirect/config_flow_start/?domain=open_hvac) or choose **Settings → Devices & services → Add integration → Open HVAC**.
2. Select your connection. Start with monitoring. Clear the setting changes option if it is selected. Compare two updates with the panel on the controller.
3. As an administrator, open **Open HVAC** in the sidebar. Select **Set baseline** before service and **Changed** afterwards. [Learn how to compare readings and export a report](https://github.com/artepe/Open-HVAC/blob/main/docs/SERVICE_DESK.md).

Nine profiles support optional controls. Before enabling changes, confirm the equipment identity and match a fresh reading to a value on the controller itself. Record the original setting. Changes can take effect immediately.

## Help and updates

Back up your configuration before switching from a manual install. Marketplace manages the same `custom_components/open_hvac` folder. Use one copy and one connection per controller. [Installation and troubleshooting](https://github.com/artepe/Open-HVAC/blob/main/docs/HOME_ASSISTANT.md) · [Report a problem](https://github.com/artepe/open-hvac-marketplace/issues)

This repository contains the installable integration and its drivers. Development and testing happen in [Open-HVAC](https://github.com/artepe/Open-HVAC). Please omit addresses, serial numbers and site names when reporting a problem.

An independent project distributed under the [MIT License](LICENSE). No affiliation with Ouman, Airfi or NIBE.
