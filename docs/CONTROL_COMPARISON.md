# Which tool can change this setting?

This comparison covers published controls reviewed on 30 December 2026. A model can have several connection paths. A supported read, a writable value, a verified readback and a physical effect are four different claims. The comparison uses project documentation and Open-HVAC tests. No competing product was tested side by side on hardware.

The tables describe standard Home Assistant support and individual service tools. [Advanced 1.2.0](ADVANCED.md#controller-guide) adds three serial room-control profiles to Home Assistant and brings the separate tools into one download. Its new control paths have been exercised with simulated replies.

## Choose by task

| Task | Open-HVAC | Alternative and selection advice |
| --- | --- | --- |
| Adjust a networked Ouman EH-800 | The [USB driver](EH800B_USB.md) offers 15 L1 settings, including curve, supply limits and PID. | [Home Assistant EH-800](https://www.home-assistant.io/integrations/ouman_eh_800/) has room targets, operating modes and curve controls for enabled circuits over the network. Prefer it for everyday two-circuit control. |
| Service an EH-800B | The same USB driver works through the local Mini-USB port. [Bench notes](EH800B_USB_PROTOCOL.md) identify the tested firmware. | The [network integration](https://www.home-assistant.io/integrations/ouman_eh_800/) explicitly excludes the EH-800B. Check the service connector before selecting an adapter. |
| Edit an EH-203 curve or restore settings | The separate [RS-232 panel](../tools/eh203_panel/README.md#changing-settings) offers 21 setpoints, double reads, readback and undo. Home Assistant's native serial profile monitors only. Its MODBUS-200 profile can change three targets with identification. | [EH-203 Manager](https://github.com/ollavarma-create/ouman-eh203) documents curve editing and approved restore paths for 2.15. Consider it for a compatible backup workflow. Check firmware-specific limits before choosing either tool. |
| Set Airfi ventilation | [Model 60](../tools/airfi/README.md) exposes levels 1–5 after verification. An active fault, incompatible mode or unstable request blocks a change. Motor presets are separate commissioning operations. | [Airfi's integration](https://github.com/airfioyab/airfi-homeassistant) documents temperature, sauna, fireplace and boost controls. [ha-airfi](https://github.com/janmilinds/ha-airfi) covers additional models and fan functions. These offer broader everyday operation where compatible. |
| Control a NIBE F1345 or F1355 | The Home Assistant profiles receive telemetry only. [F1345 Service Pro](../tools/service_pro/nibe/README.md) on macOS adds USB register inspection, snapshots, bounded settings and a write log. [F1355](../modules/nibe-f1355/README.md#changing-settings-experimental) has a separate experimental NibeGW writer. | [Home Assistant Nibe Heat Pump](https://www.home-assistant.io/integrations/nibe_heatpump/) supports control on compatible connections and lists both models. Choose it for direct Home Assistant control. Check which writable registers the actual pump exposes. |
| Work on an Ouflex application | Original Ouflex allows mapped numbers, selections and switches. [Ouflex A](ouman/ouflex/ouflex-a.md) monitors a supplied map. Open-HVAC has no live Ouflex A programming path here. | [Ouman Ouflex BA Tool](https://ouman.fi/tuote/ouman-ouflex-a-xl/ouflex-ba-tool-ohjelmointityokalu/) supports licensed programming and graphics. Use the vendor engineering tool for a production application. |
| Manage alarms and multiple sites | [Service Desk](SERVICE_DESK.md) compares a local visit across configured controllers. [Fidelix](../tools/fidelix/README.md) works on saved lists and separates alarm activity from acknowledgement. | [Kiona Web Port](https://www.kiona.com/products/web-port) offers multi-site operation, fine-grained rights, alarm workflows and scheduled reports. [Fidelix webVision](https://support.fidelix.com/en/knowledge/webvision7) manages live alarms, history and user rights. These address ongoing operations. |

## Service Desk control coverage

The [connection registry](../custom_components/open_hvac/profiles.py) defines 18 Home Assistant profiles in source. Nine can offer controls. The exact list of settings depends on the loaded application, device identity, firmware and permissions.

| Connection | Available in Service Desk after setup |
| --- | --- |
| Ouman EH-201/V, EH-201/L, EH-203 over MODBUS-200 | Respectively hot water, L1 room, or L1 room, L2 room and hot water targets. See the [automatic acknowledgement warning](HOME_ASSISTANT.md#ouman). |
| Ouman A203, C203 and S203 over Modbus TCP | Two room targets per matching application version |
| Ouman EH-800 or EH-800B over USB | 15 L1 settings |
| Original Ouflex over Modbus TCP | Selected writable numbers, switches and lists with bounds in a verified map |
| Airfi Model 60 over Modbus TCP | One ordinary fan level selector |
| Other nine profiles | Monitoring only. This includes Ouflex A, the EH-201/V, EH-203 and Lämpöässä 203GT native RS-232 profiles, the three C203/S203 USB or RTU paths and both NIBE feeds. |

The desk is useful when one technician needs to compare readings across makes during a visit. Choose a dedicated system for unattended alarm routing, per-site roles or a manufacturer-specific control sequence. Never use an offline report as evidence of a current alarm state.
