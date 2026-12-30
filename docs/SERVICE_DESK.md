# Open-HVAC Service Desk

Use one screen to check readings, review alarm indicators and compare a controller before and after a service visit. The Home Assistant panel follows existing connections. The offline viewer works with saved records on your own computer.

## Try it in a minute

Open **Service-Desk.html** from either extracted 1.1.0 ZIP. From a Git checkout, open [tools/service_desk/index.html](../tools/service_desk/index.html) locally. The demo has no network connection. Reload it to undo all simulated changes.

1. Choose **Airfi Model 60** and **New baseline**. Replace the sample baseline.
2. Open **Controls**, edit the reported fan level, select **4 - Boost**, then choose **Review change** and **Simulate change**.
3. Choose **Changed**. Check the original level, the new value and the readback in **Recent changes**.
4. Choose **NIBE F1345 → Attention** for a missing sensor. Open **Ouman Ouflex A → Attention** for an active alarm that is also waiting for acknowledgement.
5. Choose **Save report**. The text file summarizes models and counts. Check it before sharing.

## Connect controllers

Install the [Home Assistant package](HOME_ASSISTANT.md) and add a connection for each controller. Give identical controllers distinct names in **Devices & services**. Sign in as an administrator and choose **Open HVAC** in the sidebar. The panel needs the Home Assistant frontend. Entities also work on a headless installation.

The screen reads the integration cache every five seconds while visible. Updating the view sends no extra requests to a controller. The chart keeps up to 180 views in memory per numeric point, including repeated values between polls. It is a session trend. Use Home Assistant history for long-term recording.

| Status | What to check |
| --- | --- |
| Waiting | A NIBE connection needs its first valid packet. Check the sender and listener port. |
| Read failed or offline | Check the controller identity, connection and integration status. Failed polls hide cached values. |
| Stale | A polled connection has gone over 90 seconds without success, or a telemetry connection has no usable values left. NIBE values expire independently. |
| Attention | Check unavailable readings, fault indications and pending acknowledgements against the physical panel. An inactive circuit can also have missing readings. |
| Controls locked | The profile supports changes. Use **Configure** to verify a panel value before enabling them. |
| Monitor only | This connection has no control path in Service Desk. See the [control comparison](CONTROL_COMPARISON.md) for separate service tools. |

**Before servicing**, wait for two updates and verify that the displayed point and value agree with the controller. Check the [MODBUS-200 alarm warning](HOME_ASSISTANT.md#ouman) before connecting. On the EH-800, settings take about 15 seconds to load and refresh every five minutes. Last poll describes the connection, not the age of every reading.

## Compare and change one setting

1. Choose **Set baseline** to remember the displayed values for all controllers in this tab. Choose a reading to plot it. Missing readings are excluded from numeric comparisons.
2. Open **Controls** on the exact controller. Select **Edit** beside a permitted setting. The desk offers the limits or choices from that connection.
3. Check the controller name, setting and old and new values. **Review change** prepares one operation for this administrator connection. It expires in 45 seconds. A new preview for the same controller replaces the previous one.
4. **Send once** applies the existing driver checks, including a current-value comparison, and requests readback. A changed value, lost permission, reload or expired preview stops the operation. A communication failure may leave the result unknown. Inspect the controller before any further changes.
5. Compare the next poll with the panel. **Changed** shows differences from the baseline. **Recent changes** shows up to 50 attempts through this integration since the connection loaded, including ordinary Home Assistant controls. A later differing reading is marked **Changed again**. A matching readback confirms a register value only.

Only the original Ouflex, the EH-800 family, the six Ouman Modbus setpoint profiles and Airfi Model 60 have optional changes here. For Airfi, check for active alarms or special modes. For the EH-800, a change is saved to flash immediately. The manual position can move a real valve. There is no batch write, alarm acknowledgement, automatic retry or automatic rollback.

The preview belongs to Service Desk. Existing Home Assistant entity actions keep their own permission model. The sidebar and its three commands require an administrator. A server restart or entry reload clears recent changes and invalidates the association with old baselines. Refreshing the browser clears charts and baselines. The Ouflex driver's separate local write journal remains in place.

## Open saved field records

Use the **service-desk** package or a Git checkout with Python 3.10 or later. Run the following in the extracted folder. Include only the input options you need. The command creates a new local HTML page and refuses to replace an existing file.

```sh
python3 -m tools.service_desk --daikin ../unit.ewye.csv --out ../visit.html
python3 -m tools.service_desk --thermia ../before.json ../after.json --alarms ../alarms.csv --measurements ../values.csv --out ../comparison.html
```

| Source | Accepted input and interpretation |
| --- | --- |
| [Fidelix FX-3000-C](../tools/fidelix/README.md#input-format) | One or both Finnish CSV lists. Activity and acknowledgement are counted independently. Measurement value and mode changes are separate totals. Filtered lists describe only their visible rows. |
| [Thermia Mega](../tools/thermia/README.md#commands) | Two JSON files from **scan** for the same unit, in chronological order. The register map and selection must match. Labels, units and scaling come from the included map. Failed readings stay missing. Verify the unit and order yourself because scans carry no device identity or time. |
| [Daikin EWYE-CZ](../tools/daikin/README.md#capture-a-fault) | One recorder CSV. Compare the first and last complete scans. The chart uses the latest 180 observations. Each alarm seen in the recording has a row, even if it cleared before the final scan. |

These files never open a connection. Keep the generated HTML private because it contains readings. **Save report** produces a separate summary with model labels and counts only. Controller titles, addresses, point labels, timestamps and individual readings are omitted from this text export. Indicator counts can overlap and never establish that equipment is safe.
