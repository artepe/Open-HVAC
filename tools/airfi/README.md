# Airfi Model 60

Use a single local Modbus TCP client. This profile covers hardware 1.50, application 3.02, register map 2.5 (raw word 250). Check the model on the unit. These identification words describe versions and may also occur on other units.

## Monitoring

From the repository root, run `python -m tools.airfi HOST`. Replace HOST with the address on your own network. Port 502 and unit 1 are the defaults. The snapshot is JSON. The client never searches the network or changes network settings.

The Open HVAC Home Assistant package also includes this profile. Choose **Airfi Model 60** in the setup flow. Start in monitoring mode. Verify the panel reading before allowing level changes. The controller may reselect its original level within seconds. The next poll displays the level reported by the unit. Do not keep resending the command.

## What the values mean

- FC04 input addresses 1 to 3 contain version information. Use the printed register numbers directly on this version. Starting at address zero returned an exception.
- T1, T3, T4 and T5 are outdoor, extract, exhaust and supply air. The raw values are signed 16-bit integers in tenths of a degree Celsius. T2 is reserved.
- The level request (FC03, 1) and the reported level (FC04, 24) can differ. The fan presets at FC03 addresses 35 through 44 are percentages. They do not measure RPM, electrical power or airflow.
- The bypass settings are thresholds and a delay. There is no damper position feedback in this map. The alarm word includes bit 2 for the bypass fault. No alarms can be acknowledged by this tool.

## Fan control

Only the ordinary 1 to 5 selector is available as an optional control in Home Assistant. Setting zero, forcing, direct PWM mode, heating and alarm controls are excluded. The CLI requires an explicit current value and confirmation. A mismatch, active fault, emergency stop or conflicting operating mode stops the change.

For a **single** fan level change, use `python -m tools.airfi HOST --set fan_level --expected CURRENT --value NEW --confirm` with integer values from the panel. This command can move real fans. It sends at most one write and checks both the request and actual state, including a delayed check after 12 seconds.

**Commissioning only.** A separate CLI operation can change one stored fan percentage. Use the commissioning sheet and measured airflows. Changing one motor can upset pressure balance. For a qualified adjustment use `--set supply_N` or `--set extract_N`, where N is the level, together with `--expected CURRENT --value NEW --backup NEW_FILE --confirm`. Use a new file outside the checkout.

The tool saves all ten presets and rechecks them along with the operating state before writing. It requires separate motor settings, the documented 25 to 100 percent range and the level 5 maximum. It reads back the full table to check that only the requested preset changed. Never schedule these writes. After a timeout, check the panel before any further action.

## Validation

A Model 60 returned temperatures, humidity, status and presets. Short changes of the ordinary fan level were confirmed. In some cases the setting was subsequently replaced by a different level. The cause was not established. The packaged driver and preset changes have been tested offline. Retention across a power cycle has not been verified.

See the [Airfi register map 2.5](https://shop.airfi.fi/wp-content/uploads/2020/06/Airfi-Modbus-Rekisterikartta-v.-2.5.pdf) and [Model 60 installation manual, pages 15 and 24–25](https://airfi.fi/app/uploads/2024/10/60800377d2-model53mini-60-100-150-ohje-web.pdf#page=15).
