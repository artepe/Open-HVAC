# Ouman Ouflex A

Use **Ouman Ouflex A · Modbus TCP (monitoring)** in the [1.1.1 preview or a current source build](../../HOME_ASSISTANT.md#install)
of Open HVAC. This profile reads mapped values and alarms. It never writes,
imports a map over FTP or calls the legacy RPC client or application loader.

The [Advanced desktop tool](../../ADVANCED.md#reviewed-ouflex-application-points) can inspect a map offline. Its experimental setting changes require a separate site policy, documented application ID and matching controller identity. Home Assistant continues to provide monitoring only for this model.

## Connect a controller

1. On the panel, check the installed application under **System settings → Type info**.
   Under **Network settings → Modbus TCP/IP**, check the internal register
   port (normally 502). The gateway ports lead to other devices. See the
   [Ouman manual, pages 8–9](https://ouman.fi/wp-content/uploads/2020/11/YM0008A_OUFLEX-A_User-manual_ENG.pdf#page=8).
2. Get the point map for that application from the installer or project.
   Keep the file private. Use an Open-HVAC JSON map or an Ounet
   `controllertemplate` XML description with 1 to 256 supported points.
3. In Home Assistant, open **Settings → Devices & services → Add integration →
   Open HVAC**. Select **Ouman Ouflex A**, enter the address, internal port
   and configured unit ID, then paste the map.
4. Compare at least two readings with the panel. In **Configure**, select the
   points to display. Paste an updated map after an application change.
   Replacing a map resets the selection.

The integration checks the Modbus device identity before each poll. The
vendor and product must read `Ouman` and `Ouflex A`. If the gateway cannot
forward device identification or the original Ouflex answers, polling stops
before any mapped address is read. A matching model cannot prove that the
point map belongs to the running application.

## Reading a map

Check the address base, width, signedness and scaling against the installed
map. A zero-based wire offset uses `address_base: 0`. In an Ounet XML export,
the point address is one-based. The integration converts it once. It reads
the exact span of each point so gaps between mapped registers are allowed.

This fictional JSON example describes a signed two-word measurement in tenths
of a degree. Replace it with the point definitions for your own application.

```json
{
  "schema_version": 1,
  "identity": {"model": "Ouflex A", "firmware": "example", "application": "Demo"},
  "points": [
    {"key": "temperature", "name": "Temperature", "address": 101, "address_base": 1,
     "kind": "s32", "decimals": 1, "unit": "°C", "access": "R"}
  ]
}
```

Even a map that declares writable controls produces only sensors and binary
sensors. Use the actual alarm masks from the map. A single observation of
an inactive alarm cannot establish the meaning of every alarm bit.

## Evidence and limits

Earlier read-only tests on one Ouflex A confirmed Modbus device identification,
mapped measurements and an alarm word. Unmapped spans returned Modbus exception
2. These observations establish no universal unit ID or default point list.
The Home Assistant setup flow, point selection, controller mismatch and write
refusal are tested with synthetic replies. No live write or web login was tested.

For the original controller, see the [Ouflex EK1 notes](README.md).
