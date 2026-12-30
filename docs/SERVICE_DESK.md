# Open-HVAC Service Desk

Use one screen to check readings, review alarm indicators and compare a controller before and after a service visit. The Home Assistant panel follows existing connections. The offline viewer works with saved records on your own computer.

For live connections, [install Open HVAC in Home Assistant Marketplace](HOME_ASSISTANT.md#marketplace). Sign in as an administrator and choose **Open HVAC** in the sidebar. The offline examples below run separately in a browser.

## Try it in a minute

Open **Service-Desk.html** from either extracted 1.1.1 ZIP. From a Git checkout, open [tools/service_desk/index.html](../tools/service_desk/index.html) locally. The demo has no network connection. Reload it to undo all simulated changes.

1. Choose **Airfi Model 60** and **New baseline**. Replace the sample baseline.
2. Open **Controls**, edit the reported fan level, select **4 - Boost**, then choose **Review change** and **Simulate change**.
3. Choose **Changed**. Check the original level, the new value and the readback in **Recent changes**.
4. Choose **NIBE F1345 → Attention** for a missing sensor. Open **Ouman Ouflex A → Attention** for an active alarm that is also waiting for acknowledgement.
5. Choose **Service report**. Review the summary and try **Save text** or **Print / PDF**.

## Replay a three-brand visit

The following features are on `main` after the 1.1.1 preview. From the repository root or a newly built Service Desk package, run the following command with Python 3.10 or later. No additional libraries or devices are needed.

```sh
python3 -m tools.service_desk --example --out Recorded-Visit.html
```

Open the new HTML file. The **Simulated archive** label distinguishes this synthetic example from a field recording. The same readers process both. The example runs without network access, and all controls are disabled.

| Where to look | What to verify |
| --- | --- |
| Daikin EWYE-CZ · Alarm history | Both circuits show a low pressure ratio at +10 s. Both clear at +15 s. Water flow loss appears at +20 s. A first-to-last comparison alone misses the first two alarms. |
| Points needing attention · Thermia Mega | The brine inlet reading is unavailable. The report counts it as lost. Select **Changed** to see the supply temperature rise from 38.1 to 39.4 °C. |
| Points needing attention · Fidelix | One alarm is active and acknowledged. Another has returned to normal and still awaits acknowledgement. |
| Service report | Three sources, three distinct Daikin alarms, two seen only between the first and last scans, and one lost Thermia reading. The report identifies the data as simulated. |

![Recorded visit with scan-relative alarm events from both Daikin circuits and the pressure drop trend](recorded-visit.png)

In either demo or a live visit, choose **Points needing attention** to review all controllers together. Select a row to open the corresponding **Attention** list. Missing connections appear even when there are no points to count. The summary counts flagged points once. A Fidelix list total can represent many individual alarms. **Changed readings** lists only controllers with differences between two usable values.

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

1. Choose **Set baseline** to remember the displayed values for online controllers in this tab. Choose a reading to plot it. Missing readings are excluded from numeric comparisons.
2. Open **Controls** on the exact controller. Select **Edit** beside a permitted setting. The desk offers the limits or choices from that connection.
3. Check the controller name, setting and old and new values. **Review change** prepares one operation for this administrator connection. It expires in 45 seconds. A new preview for the same controller replaces the previous one.
4. **Send once** rechecks the preview after any poll in progress. A changed reading, failed poll, renamed controller, lost permission, reload or expired preview can stop the operation. The driver checks the current value and requests readback. A change already sent can finish even if the browser disconnects. Check the physical panel before any further changes if the result is uncertain.
5. Compare the next reading with the panel. **Changed** shows differences from the baseline. **Recent changes** shows up to 50 attempts through this integration since the connection loaded, including ordinary Home Assistant controls. Select the controller again after a reload.

| Recent changes | Meaning |
| --- | --- |
| Unconfirmed | The driver could not confirm the requested value. The controller may have applied it. |
| Read back · Awaiting next reading | Immediate readback matched. The desk is waiting for a fresh read of that setting. Cached EH-800 settings do not count. |
| Next reading matched or differed | The first subsequent usable reading agreed or disagreed with the request. A match cannot establish physical operation. |
| Now different | A later reading of the most recently changed setting differs after an initial match. |
| Superseded before next reading | Another attempt on the same setting arrived before the follow-up reading. |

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
| [Daikin EWYE-CZ](../tools/daikin/README.md#capture-a-fault) | One recorder CSV. Compare the first and last complete scans. The chart uses the latest 180 observations. Pump speed and unit pressure drop are included when the recording contains both. A single scan has no comparison. |

**Alarm history** on `main` derives events from each scan's alarm words. The viewer keeps the latest 180 events and counts all transitions across the entire recording. An alarm active in the first scan has an unknown start time. A reappearance contributes another transition but still counts as one distinct alarm. **Transient alarms** counts distinct alarms absent at both endpoints. Elapsed times measure when scans finished. Events between consecutive scans can go unobserved.

These files never open a connection. Keep HTML generated from real inputs private because it contains readings. Use a directory outside the checkout for real records.

## Share a service report

Choose **Service report** to capture the current view of all controllers. **Save text** and **Print / PDF** use the same snapshot. Close and reopen the preview for a newer sample. The report includes model names, connection status and counts. It omits controller titles, addresses, point names, timestamps and individual readings.

Read **Indicator changes** alongside **Availability**. A missing reading does not count as a cleared alarm. Fidelix rows show totals from the supplied lists. Activity and acknowledgement can overlap. Check the controller before concluding that a fault has cleared.

To make a PDF, choose **Print / PDF**, then select the browser's PDF destination. Turn off browser headers and footers, which can add a local path, address or date. Check the finished file before sharing it.
