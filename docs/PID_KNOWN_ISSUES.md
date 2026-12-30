# EH-800B PID and valve notes

Notes from one EH-800B installation with firmware V3.1.3, tested in December 2026. The valve is driven by the controller's L1 circuit.

## PID settings 56, 57 and 58

The P band (56), I time (57) and D time (58) were each raised by one step and set straight back while the valve and the supply water were logged every two seconds. The controller stored every value, and the reported valve position didn't change after any of the three writes. The supply water was above its setting at the time, so the valve was already at 0 %.

## Step test

The supply water point at −10 °C (property 69) was lowered from 56 °C to 30 °C. At −8 °C outdoors this dropped the calculated supply setting from 54.1 °C to 32.8 °C.

- The controller closed the valve from 37 % to 13 % in about 110 seconds and then held it there while the water cooled.
- The supply water started to fall about 90 seconds after the step and went from 53.5 °C to 37.4 °C in 3.5 minutes, without oscillating.
- The USB connection dropped at that point, so the settling time and the step back up weren't recorded.

## Control mode, manual position and valve direction

Writing the control mode (59), the manual valve position (92) and the valve direction (94), even when each was set straight back, made the controller re-initialise the valve. It looked like a calibration run: the reported valve position jumped between 0 % and 100 %, and the supply water swung between about 41 °C and 54 °C for about 15 minutes.

Afterwards the reported position was out of step with the real valve for a while. It showed 0 % while the supply water stayed at its maximum, so when the curve was lowered the controller didn't close the valve. Writing every setting back from a backup taken before the tests brought normal control back, and the step test above was run after that.

In this test the PID writes on their own didn't cause that, so an earlier report that changing the PID values upset the valve may have had the same cause.

## Separate simulated-heating bench run on 30 December

The controller was real. The heating load was simulated. The three
tuning settings were changed one step each and restored. Service Pro now
shows the P band in °C and the I time in seconds according to
[Ouman's manual, page 54](https://ouman.fi/wp-content/uploads/2021/11/XM1198B_EH-800-kayttoohje_v.3.1.3_FIN_PRINT.pdf#page=54).
The D time scale is unconfirmed and its value is shown raw. No tuning
change was left in place and the control algorithm was unchanged.

A one-step change and restoration of 92 left the immediate reported
position unchanged. The recorded position rose about 49 percentage
points several minutes later. Control mode 59 and motor direction 94 were left untouched.
The measured supply rose above its target before returning to it.
The cause and actual shaft position were not established. The
[read-only comparison](../tools/eh800/README.md#observe-the-valve-and-compare-a-pi-model)
starts from the first reported position. Across 59 samples the remaining
58 estimates differed from the reported position by 5.23 percentage
points on average and 8.84 at most. This trace cannot diagnose a PID fault.

## What this means

- Change the PID values in small steps and watch the supply water for a few minutes after each change.
- Don't write 59, 92 or 94 from scripts or automations. The integration doesn't expose 59 or 94. It does expose 92, which moves the real valve in manual mode.
- If the reported valve position no longer matches the supply water (for example 0 % with the supply water at its maximum), check the settings against your notes and write back any that differ. That is what brought control back here.
- Every `SET PROPERTY` is saved to flash immediately and there is no automatic rollback. Write down the current value before you change it.
