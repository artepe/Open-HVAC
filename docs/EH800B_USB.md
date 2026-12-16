# Ouman EH-800B USB integration for Home Assistant

`custom_components/ouman_eh800` talks to an EH-800B over its service Mini-USB port (USB CDC ACM). It is a YAML platform without a config flow and needs `pyserial==3.5`.

## Status

**Version 1.0.1** (part of Open-HVAC 1.0.1).

- The USB commands were tested on an EH-800B with firmware V3.1.3 in December 2026. See the [protocol reference](EH800B_USB_PROTOCOL.md) for the scope of those tests. The 1.0.1 error handling was tested with simulated replies.
- The 15 number entities use the same property numbers, names and limits as the controller's own property list.
- The USB driver is covered by unit tests.
- Compared with v0.1.2, this version fixes three problems. The sensor platform no longer calls a config-entry-only refresh, which current Home Assistant rejects for YAML platforms. Number entities read their real values with `GET PROPERTY` instead of showing built-in starting values. A late reply to an earlier command no longer hides the reply the driver is waiting for.
- v0.1.2 stays on the [`stable/v0.1.2`](https://github.com/artepe/Open-HVAC/tree/stable/v0.1.2) branch.

## What it provides

- One `MEASUREMENTS` request every 15 seconds and 28 indexed measurement sensors. Some channels are identified; the rest keep generic names. Measurements have not been calibrated independently.
- Fifteen L1 number entities. Values are read with `GET PROPERTY` every five minutes and written with `SET PROPERTY`. The sensor and number platforms share one lock on the serial port.
- The five curve entities are the points of the 5-point heating curve at its default outdoor temperatures (−20, −10, 0, +10 and +20 °C). They only take effect when the controller uses the 5-point curve.
- An example dashboard in [lovelace-ouman-l1-dashboard.yaml](../examples/lovelace-ouman-l1-dashboard.yaml).

## Safety

- Every write is saved to the controller's flash straight away, and there is no undo. Write down the current value before you change it.
- A change requires a matching current reading and a value within the documented and controller limits. The driver sends at most one `SET PROPERTY` and verifies the result with a separate read. If confirmation fails, the entity becomes unavailable until the next successful read. Check the panel before attempting another change.
- Change the PID values (P band, I time, D time) in small steps and watch the supply temperature. Property 92 (manual valve position) moves the real valve when the controller is in manual mode; don't drive it from an automation. See the [PID and valve notes](PID_KNOWN_ISSUES.md).
- Use one program at a time on the USB port. Stop Home Assistant's polling before you use another tool on the shell, and don't send `KEYECHO`: it restarts the controller.

## Installation

1. Copy `custom_components/ouman_eh800` to `/config/custom_components/ouman_eh800` on Home Assistant.
2. Find the USB serial path on your host. The tested path was `/dev/serial/by-id/usb-OUMAN_Ouman_EH-800-if00`.
3. Add the platforms to `configuration.yaml`. Merge them into existing `sensor:` and `number:` sections instead of repeating the keys.

```yaml
sensor:
  - platform: ouman_eh800
    port: /dev/serial/by-id/usb-OUMAN_Ouman_EH-800-if00

number:
  - platform: ouman_eh800
    port: /dev/serial/by-id/usb-OUMAN_Ouman_EH-800-if00
```

4. Run `ha core check` and restart Home Assistant if it passes.
5. Check current values in **Developer Tools → States**. Old Lovelace history does not show whether readings are current.

Independent project, not affiliated with or endorsed by Ouman Oy. See the [PolyForm Noncommercial License 1.0.0](../LICENSE).
