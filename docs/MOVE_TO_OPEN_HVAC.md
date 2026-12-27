# Move from the separate EH-800 and Ouflex integrations to Open HVAC

`ouman_eh800` and `ouman_ouflex` are older than the combined **Open HVAC** integration. Open HVAC now has the same measurements and settings, so one integration is enough. The separate ones keep working and get fixes, but no new features. They will be removed in a later release.

**Version 1.0.1 of Open HVAC only reads these two controllers.** Move when you have a later release or the current source.

## Before you start

- Make a backup of Home Assistant.
- Write down the entity IDs that you use in dashboards, automations and scripts.
- Write down the current values of the settings you change from Home Assistant.

Moving does not change anything in the controller.

## EH-800 and EH-800B

1. Remove the `ouman_eh800` platform from `sensor:` and `number:` in `configuration.yaml` and restart Home Assistant.
2. Open **Settings → Devices & services → Entities**, search for `ouman_eh800` and delete the old entities. Home Assistant keeps their history. A new entity cannot get an ID that an old one still has.
3. Add the **Open HVAC** integration and choose **Ouman EH-800 / EH-800B · USB**. Enter the same serial device path.
4. Under **Changes to settings**, allow changes if you need them. Pick a setting and enter the value that the controller's panel shows for it.
5. Give the new entities the old entity IDs, at least the ones that you wrote down. Dashboards, automations and the history then continue under the same ID.
6. Delete the folder `custom_components/ouman_eh800`.

## Ouflex

1. If you pasted your own point map, have it at hand. A map that came from the controller can be read again.
2. Delete the Ouflex entry in **Settings → Devices & services**. Home Assistant removes its entities and keeps their history.
3. Add the **Open HVAC** integration and choose **Ouman Ouflex · Modbus TCP**. Enter the same address, port and unit ID. Leave the point map empty to read it from the controller, or paste your own.
4. Compare several values with the panel. The map on the controller can be from an earlier application, if the application has been changed or restored.
5. Under **Changes to settings**, allow changes if you need them. You can also do this later under **Configure**.
6. If you do not want every point, open **Configure → Choose points**.
7. Give the new entities the old entity IDs, as above.
8. Delete the folder `custom_components/ouman_ouflex`.

## What is different

| | Separate integrations | Open HVAC |
| --- | --- | --- |
| Entity IDs | `sensor.ouman_outdoor_temperature`, `sensor.ouman_ouflex_…` | `sensor.ouman_eh_800_eh_800b_usb_outdoor_temperature`, `sensor.ouman_ouflex_modbus_tcp_…` |
| Changing settings | EH-800: always on. Ouflex: a checkbox | Off until a value from the panel matches a fresh reading |
| Settings while changes are off | EH-800: always numbers. Ouflex: sensors | Sensors |
| EH-800 measurements | Every 15 seconds | Every 30 seconds |
| EH-800 settings after a start | Read before the entities appear | Unavailable for about 15 seconds, then read every 5 minutes |
| EH-800 digital input | A sensor with the value 0 or 1 | A binary sensor, so it cannot take over the old ID |
| Ouflex register, data type and access as attributes | Yes | No. Alarms still have `raw`, `unacknowledged`, `priority` and `group` |
| Log of Ouflex changes | `.storage/ouflex_….jsonl` | `.storage/open_hvac_….jsonl` |
