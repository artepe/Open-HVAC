# Home Assistant load management

## Scope

This document records a supervised, site-specific load-management experiment using
Home Assistant, three-phase current measurements, a single-phase heat pump, a
Mango Tuya Local controller and a Tesla Wall Connector. It is an implementation
note, **not a generally safe or hardware-certified controller**. Entity IDs,
phase assignment, current limits, timing and compressor-speed scaling must be
verified for each installation.

Do not copy the example thresholds below as electrical design limits. Keep the
installation's protective devices and equipment protections authoritative.

## Control path and observed behavior

The experiment used the Mango parameter **Comp Set Heat Max Speed** (displayed as
“Compressor Heat Max Speed”), rather than a generic maximum-RPS parameter. The
setting was exposed in Home Assistant as a writable numeric entity. The control
loop watched the highest measured phase current, reduced the heat-speed cap in
steps when current remained high, and raised it more slowly after a sustained
lower-current period. A dead band and delays reduced rapid toggling. The heat
pump is single-phase, while the household current constraint is phase-specific;
therefore the controller considered the maximum of L1, L2 and L3.

In one supervised run, the configured heat-speed cap stepped from 80 toward a
floor of 40 while Tesla charging was active. The compressor followed the cap
and the measured L3 current fell from a brief peak above 30 A to about 26.5 A.
It remained above the controller's 24 A reduction trigger at the 40 setting.
This shows that the Mango write path changed the selected parameter and that
the observed compressor speed followed it during that run. It **does not**
show that the controller can always keep every phase below 24 A or 30 A. The
compressor reached its configured floor before the measured current reached the
reduction target.

The upward recovery path was configured but has not been confirmed by a complete
observed low-load recovery cycle. The speed scale is device-specific and remains
unverified. Do not treat 40, 80, or the observed relationship between the setting
and physical speed as transferable defaults.

## Tesla and ESP32 limitations

The Tesla Wall Connector Gen 3 local vitals endpoint provided telemetry in this
installation, but no supported current-limit write operation was available
through that interface. Tesla charging power was reduced by the operator through
the vehicle/app during the test. The Home Assistant experiment therefore did not
demonstrate automatic Tesla current control. A separate, explicitly supported
Tesla control interface would be required before claiming that capability.

No successful end-to-end test established that an ESP32 board automatically
changes Tesla charging power in response to the phase-current measurements.
Treat ESP32-based charging control as unverified until the board's firmware,
communications, acknowledgement, fail-safe behavior and measured response have
all been tested on the actual installation.

## Design and commissioning checklist

Before enabling an automatic controller:

1. Confirm each current sensor's phase, units, sign, update interval and behavior
   when unavailable. Compare readings with a trusted meter.
2. Confirm which phase supplies the heat pump and which loads can raise current
   on each phase. A whole-house maximum-phase trigger may reduce heat on a phase
   unrelated to the heat pump.
3. Verify the exact writable Mango entity, parameter description, device bounds,
   step size, write acknowledgement and readback. Stop on stale data, failed
   writes, compressor faults, defrost conditions or unexpected manual changes.
4. Choose thresholds below the installation's applicable limits with enough
   margin for sensor error, reporting delay and actuator response. A slow
   compressor response cannot prevent a short current excursion.
5. Define explicit lower and upper caps, step sizes, dwell times and a safe
   recovery path. Never write outside the equipment manufacturer's limits.
6. Test with an operator present. Log phase currents, requested cap, readback,
   actual compressor speed, electrical power, relay state and fault state.
   Verify both reduction and recovery before relying on automation.
7. Provide a clear manual disable and ensure a communication failure cannot
   repeatedly issue writes or leave operators unaware of the last cap.

This strategy is supervisory load reduction. It is not a substitute for
overcurrent protection, phase protection, a certified energy-management system,
or the equipment's own safety controls.
