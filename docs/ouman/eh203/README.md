# Ouman EH-203 research

The EH-203 exposes a native serial interface. This section separates measurements
on two firmware builds from interpretations that still need a working sensor
or a physical output measurement.

| Start here | What you will find |
| --- | --- |
| [Alarm handling](alarms.md) · [Status counts](status-counts.csv) | Trend status predicate, ID 46 hypotheses, experimental Home Assistant diagnostic and limits |
| [2.16 bench report](2.16/README.md) | All three series, hardware evidence, sensor faults, settings, operating modes, relays, tuning, clock, alarms and unresolved questions |
| [2.16 transport follow-up](2.16/transport-20261221.md) | Address aliasing, frame boundaries, USB timing, startup and hardware investigation |
| [2.16 supply calculation](calculation-216.md) | Byte offsets for L1 and L2, the shared curve mode, interpolation and update delays |
| [2.16 measurements](2.16/README.md#data-dictionary) | Ten tables covering 4,453 exchanges, 71 regular IDs, 88 field candidates, test outcomes and 1,771 calculation samples |
| [2.18 serial research](../EH203_RS232.md) | Wiring, framing, original 2.18 experiments, evidence from the Windows tools, and the virtual display |
| [Common field map](fields.csv) · [License notice](NOTICE.txt) | Prior field definitions, data types, units, scales and provenance |
| [Offline decoder and estimator](../../../tools/eh203_calculation_216.py) · [Tests](../../../tests/test_eh203_calculation_216.py) | Build-checked decoding of stored replies and the 0 °C curve estimate |
| [Panel documentation](../../../tools/eh203_panel/README.md) | Running the existing display |

## Findings for integrators

* **Use ID 15 offsets 14 and 26 for the calculated targets on the tested 2.16 build.**
  Offset 15 tracked the L2 curve contribution. The reported terms can differ from
  the target by a degree after limiting.
* **Read both curves after a mode change.** A change in one circuit affected
  the other. The intermediate temperatures changed later than the mode flags.
* **Allow time for the calculation to settle.** A single response can contain
  a new L1 term alongside an old L2 term. Repeated reads can still show the
  previous pair.
* **Keep ID 46 out of routine monitoring.** Its effect on the event queue is
  unresolved. A sensor fault, a calculated target, a drive command and a
  measured temperature are different quantities.
* **Support is build-specific.** The 2.16 experiments add offline research tools.
  Live profile support and the panel's write permissions are unchanged.
