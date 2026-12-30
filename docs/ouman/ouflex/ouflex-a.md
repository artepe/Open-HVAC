# Ouman Ouflex A

**Research status.** Open HVAC has not bypassed Ouflex A access controls.
We verified device identification, mapped measurements and one alarm word
over Modbus TCP on one controller. Retrieving an editable project and
installing an application without Ouflex BA Tool remain unverified.
The original Ouflex RPC client and application loader target a different model.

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

## Check readings without Ouflex BA Tool

1. Record the platform and application versions under **System settings → Type info**.
   Open **Point info → Wiring info** and note the name, point ID, value and unit
   for each input or output you want to check. A panel point ID does not tell
   you the Modbus register address.
2. For a sensor on a separate bus device, open **Point info → Bus points**.
   Compare the device's timeout and error counts at the start and end of the
   observation. These counters describe the link from the controller to
   the bus device. Check the Home Assistant connection separately.
3. If your account allows it, export an existing trend as CSV under **Trends**.
   Ouman lists DiscoveryTool as an alternative to BA Tool for local PC login.
   The **Service** role can also view the device and Modbus error logs.
4. With a matching map, compare timestamps, units and values in Home Assistant
   with the panel or CSV during a normal heating cycle. For example, watch
   supply temperature, return temperature and the valve command as the load
   changes. A valve command alone cannot confirm physical movement.

Without a map, keep the panel readings and trend as a reference. Ask the
installer for the running application's point list before assigning registers.
Keep site exports private.

See the [Ouman Ouflex A manual](https://ouman.fi/wp-content/uploads/2020/11/YM0008A_OUFLEX-A_User-manual_ENG.pdf#page=13),
pages 9, 13–14, 22 and 30–31.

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

On the test controller, a read spanning an unmapped register returned Modbus
exception 02 (illegal data address). That reply confirms that the request
reached a Modbus server. Check the starting address and length against the
application map. A timeout alone cannot establish that a firewall blocked the
request. The test established no universal unit ID or default point list.

The Home Assistant setup flow, point selection, controller mismatch and write
refusal were tested with synthetic replies. The Advanced setting checks also
used simulated replies. The bench test did not cover web login or writes.

For the original controller, see the [Ouflex EK1 notes](README.md).
