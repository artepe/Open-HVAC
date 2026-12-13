# Ouman EH-800B USB integration for Home Assistant

`custom_components/ouman_eh800` talks to an EH-800B over its service Mini-USB port (USB CDC ACM). It is a YAML platform without a config flow and needs `pyserial==3.5`.

## Versions

- **v0.1.2** ([`stable/v0.1.2`](https://github.com/artepe/Open-HVAC/tree/stable/v0.1.2)) is the last version confirmed working on the physical EH-800B test unit. That is one installation, not a compatibility certification.
- **v0.1.3** (`main`) fixes two problems in v0.1.2. The sensor platform no longer calls a config-entry-only refresh, which current Home Assistant rejects for YAML platforms. Number entities read their real values with `GET PROPERTY` instead of showing built-in starting values. The `GET PROPERTY` command was tested on the same controller, but v0.1.3 as a whole has not been run on hardware yet.

## What it provides

- One `MEASUREMENTS` request every 15 seconds and 28 indexed measurement sensors. Some channels are identified; the rest keep generic names. Measurements have not been calibrated independently.
- Fifteen L1 number entities. Values are read with `GET PROPERTY` every five minutes and written with `SET PROPERTY`. The sensor and number platforms share one lock on the serial port.
- An example dashboard in [lovelace-ouman-l1-dashboard.yaml](../examples/lovelace-ouman-l1-dashboard.yaml).

## Safety

**Do not change PID properties 56, 57 and 58 (P band, I time, D time)** on a heating system in use. They are writable here, and changing them coincided with abnormal valve operation on the test controller. Property 92 (manual valve position) moves the real valve. See the [PID and valve warning](PID_KNOWN_ISSUES.md).

There is no restore action and no automatic rollback. Write down your controller settings before changing them.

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

Independent project, not affiliated with or endorsed by Ouman Oy. MIT license.
