# Function blocks

An Ouflex application is a list of function blocks whose pins point to objects. The controller has 46
block types. Each one is a small ARM library in the user's own controller. This page describes our own
catalogue and models of them. **No vendor library is in the repository.**

| File | Content |
| --- | --- |
| [ouflex_blocks.json](../../../../tools/service_pro/service/ouflex_blocks.json) | Catalogue: group, purpose, inputs and outputs with type and default, units, SHA-256 of the known library version |
| [ouflex_blocks.py](../../../../tools/service_pro/service/ouflex_blocks.py) | Reads the catalogue and holds a simulation model of every block |
| [ouflex_runtime.py](../../../../tools/service_pro/service/ouflex_runtime.py) | Runs a compiled application on the computer with the models or with the user's own library files, together with its [alarms and schedules](FORMAT.md#alarms-and-schedules-at-run-time) |

```sh
cd tools/service_pro/service
python3 -B ouflex_runtime.py check "$DEVICE"                # local libraries against the catalogue
python3 -B ouflex_runtime.py run "$DEVICE" --models --seconds 600 --every 60 --set 851968=-10 --show 5046272
```

## Evidence

| Level | What it covers |
| --- | --- |
| Physical controller | The `Add` block of [InternalSum](BENCH.md) and the original EK1 application. The setpoints that the libraries give for a recorded 200 s live test were exact, the heating outputs within about 0.2 percentage points |
| Original files | Names, order, types and default values of all pins, and the wiring rules below |
| Offline | 45 models give the same value as the library on every pin: 400 random series of 250 steps for each block. The whole EK1 application (1406 values each second, two random runs of 600 s) differs in 6 points. All of them come after the hot water controller |
| Assumption | That the timing of the real controller is like the simulated one. Jitter and the load of the processor are not modelled |

`tests/test_ouflex_blocks.py` replays 45 short series that were recorded from the libraries and needs no
private files. With `OUFLEX_DEVICE` set to a local copy, `tests/test_ouflex_runtime.py` compares the
models with that copy's own libraries.

**`HW_Pid` has only an approximate model.** It is the manufacturer's adaptive hot water algorithm with an
automatic band, a boost and anticipation. We do not write it again. The model is the plain controller, and
the exact behaviour comes from the user's own library file.

## Behaviour that matters when an application is designed

- **`Pid` integrates over a pause.** `P` is a proportional band, so the gain is 100 / P. The time of the
  last run starts at zero and stands still while `Enable` is off. The first run after a start or a pause
  therefore integrates over the whole pause, and the output can jump to its limit. `Hold` keeps the output
  and lets the time run, so it is the better way to stop a control loop for a while.
- `Average` without a connected input gives "not a number". `And` without inputs is on.
- `Curve_5p` has fixed ends at −20 and +20 °C. It writes `In2` and `In4` back if they are outside.
- `DataStorageAn` stores a change only when its whole units reach `ChangeToSave`.
- `Limit`, `Pid` and `Curve_5p` with a minimum above the maximum do not report an error.
- `MotorDriverV` and `MotorDriver3p` need positive running times. With a negative opening time the model
  of the three-point driver differs from the library.
- The alarm blocks do not wait. They pass the delays to their alarm object, which waits, keeps the
  state and reports it back.

## Wiring rules of the original application

These hold for all 2092 pins of EK1:

- A real pin reads and writes real points, and a binary pin binary points. The two are never mixed.
  `AnToBin` and `SwitchAn` convert between them.
- A result goes to a new internal point. No point has two sources.
- A group may use a result of a later block or of another group. It then gets the value of the previous
  cycle. EK1 does this in 26 places inside its groups and in 265 places between them.
- Groups have priority 0 and run every 100, 200 or 1000 ms.
- An alarm block reads the state (property 36) and the acknowledgement (0) of its alarm object and writes
  the delays (619, 620), the priority (538), the group (613) and the acknowledgement (632).
- An input without a source has object 0 and property 0. Blocks leave out only the inputs that the
  catalogue marks as optional. Other inputs without a source keep their default.

The factory application uses one more library, `libouman_helpers.PointTransferAnalog`. It copies `InputPoint` to
`OutputPoint`. With `Mode` on it also copies a change of `OutputPoint` back. The compiler does not use it.

## The blocks

`?` marks an input that the block leaves out when nothing is connected. `!` marks an input whose value the
block also changes.

### Math

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| Add | Output = A + B1 + … + B8. | `A` `B1?`…`B8?` | `Output` |
| Average | Mean of the connected inputs. Connect at least one: the result is otherwise not a number. | `Input1?`…`Input8?` | `Output` |
| Limit | Keeps Input between Min and Max. The effects tell how much the limits changed it. | `Input` `Min` `Max` | `Output` `MinLimitEffect` `MaxLimitEffect` |
| Multiply | Output = A × B1 × … × B8. | `A` `B1?`…`B8?` | `Output` |
| Subtract | Output = A − B1 − … − B8. | `A` `B1?`…`B8?` | `Output` |

### Compare

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| Compare | Tells whether A is greater than, equal to or less than B. | `A` `B` | `GreaterThan` `Equal` `LessThan` |
| Equal | Output = A equals B exactly. | `A` `B` | `Output` |
| GreaterOrEqual | Output = A ≥ B. | `A` `B` | `Output` |
| GreaterThan | Output = A > B. | `A` `B` | `Output` |
| LessOrEqual | Output = A ≤ B. | `A` `B` | `Output` |
| LessThan | Output = A < B. | `A` `B` | `Output` |
| Thermostat | Switches with hysteresis. Mode 0: on at the setpoint and off at Setpoint − Hysteresis, with Reverse on at the setpoint and off at Setpoint + Hysteresis. Mode 1: changes at both edges of the band. Mode 2: on inside the band. | `Enable` `Input` `Hysteresis` `Setpoint` `Reverse?` `Mode` | `Output` |
| Unequal | Output = A differs from B. | `A` `B` | `Output` |

### Logic

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| And | On when every connected input is on, also when none is connected. | `Input1?`…`Input8?` | `Output` |
| AnToBin | On when Input is anything else than zero. | `Input` | `Output` |
| Nor | On when no connected input is on. | `Input1?`…`Input8?` | `Output` |
| Not | The opposite of Input. | `Input` | `Output` |
| Or | On when any connected input is on. | `Input1?`…`Input8?` | `Output` |
| Xor | On when the inputs differ. | `Input1` `Input2` | `Output` |

### Select

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| DemuxBin_v2 | Passes Input to the output whose number is in Select. The other outputs get Default. | `Select` `Input` `Default` | `Output0`…`Output7` |
| MuxAn | The input whose number is in Select. Decimals are dropped, and Input0 is used outside 0…7. | `Select` `Input0`…`Input7` | `Output` |
| MuxBin | The input whose number is in Select. Decimals are dropped, and Input0 is used outside 0…7. | `Select` `Input0`…`Input7` | `Output` |
| PrioritySelect_v2 | The first input whose enable is on, otherwise Default. PriorityLvl tells which one: 1…5, 6 for Default, 0 when not enabled. | `Enable` `Input1Enable?` `Input2Enable?` `Input3Enable?` `Input4Enable?` `Input5Enable?` `Input1`…`Input5` `Default` `ExtPriority?` | `Output` `PriorityLvl` |
| SwitchAn | Input1 when Select is on, otherwise Input0. | `Select` `Input0` `Input1` | `Output` |
| SwitchBin | Input1 when Select is on, otherwise Input0. | `Select` `Input0` `Input1` | `Output` |

### Curves

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| Compensator | Straight line from (In1, Out1) to (In2, Out2), level outside the points. | `Input` `In1` `Out1` `In2` `Out2` | `Output` |
| Curve_5p | Heating curve of five points. The first point is at −20 and the last at +20 degrees outdoors. Moves In2 to at least −20 and In4 to at most 20. | `Input` `Out1` `In2!` `Out2` `In3` `Out3` `In4!` `Out4` `Out5` `Min` `Max` | `Output` `CurveOut` `MinLimitEffect` `MaxLimitEffect` |

### Control

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| HW_Pid | Controller for domestic hot water. Like Pid, with an automatic proportional band, a boost for fast changes and anticipation from a second measurement. | `Enable` `SetPoint` `Measure` `DeadBand` `Reverse` `P` `I` `D` `CtrlSpace` `Feedback?` `Min` `Max` `Balance` `BreakBand` `Hold?` `BoostPower?` `AnticipMeas?` `AnticipP` | `Output` `Diff` `Change` |
| MotorDriver3p | Position of a three-point actuator from its running times. Drive is 1 for open, −1 for close and 0 for stop. | `Input` `OpenTime` `CloseTime` `CalibEn?` `ForceCalib?` `DeadBand?` `BreakBand?` `ManualOn?` | `Output` `Drive` |
| MotorDriverV | Moves the position towards Input at the speed of a real actuator. Drives to zero for calibration at the start and when ForceCalib turns on. | `Input` `OpenTime` `CloseTime` `CalibEn?` `ForceCalib?` `DeadBand?` `BreakBand?` `ManualOn?` | `Output` |
| Pid | Incremental PID controller. P is a proportional band: the output moves 100 % when the measurement moves P. Reverse on is for heating. | `Enable` `SetPoint` `Measure` `DeadBand` `Reverse` `P` `I` `D` `CtrlSpace` `Feedback?` `Min` `Max` `Balance` `BreakBand` `Hold?` | `Output` `Diff` `Change` |

### Signal

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| DataStorageAn | Stores Input in one of 61 places when the change is at least ChangeToSave whole units, and shows them all. | `Input` `WriteEnable` `Location` `ChangeToSave` | `Output` `Loc0`…`Loc60` |
| SensorWatchAn | Splits the state of a measurement: value, valid, bus fault, sensor fault and manual value. | `SensorInput` | `Value` `ValueValid` `BusFault` `SensorFault` `ManualControl` |
| SignalFilter | First order filter with a time constant. A negative time constant gives a lead instead. | `Enable` `Input` `TimeConstant` | `Output` `FilterEffect` |
| ValueChangeDetect | Follows Input in steps of at least DeadBand and tells when that happened. | `Enable` `Input` `DeadBand` `Reset` | `Output` `ChangeDetected` |

### Time

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| CountUpDown | Counts edges of Input up or down between Min and Max. Reset or the first run sets InitialValue. | `Enable` `Input` `Reset?` `InitialValue` `Min?` `Max?` `Direction` `RisingEdge` `FallingEdge` | `Output` |
| DateTime | The controller's date and time. DayOfWeek 1 is Monday. |  | `Year` `Month` `Day` `DayOfWeek` `Hour` `Min` `Sec` |
| DateTimeDetect | Compares the controller's time with the connected parts of a date and time. | `Year?` `Month?` `Day?` `Hour?` `Min?` `Sec?` | `LessThan` `Equal` `GreaterThan` |
| OnOffDelay | Follows Input after it has stayed changed for the delay. | `Enable?` `Input` `OnDelay` `OffDelay` | `Output` `OnTimeLeft` `OffTimeLeft` |
| Pulse | A pulse of PulseTime on OnPulse when Input turns on and on OffPulse when it turns off. When not enabled, Input counts as off. With Mode on, running pulses also end. | `Enable` `Input` `PulseTime` `Mode` | `OnPulse` `OffPulse` |
| Pwm | On for Input percent of each Interval. | `Input` `Interval` | `Output` |
| StartDelay | Turns on when DelayTime has passed from the start or from the end of Reset. | `Reset?` `DelayTime` | `Output` `TimeLeft` |
| WeekDayDetect | Compares the controller's day of the week with DayOfWeek. 1 is Monday. | `DayOfWeek` | `LessThan` `Equal` `GreaterThan` |

### Alarms

| Block | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| AnalogAlarm | Alarm below LowLimit or above HighLimit. | `Enable` `Input` `Priority?` `Group?` `EntryDelay?` `ExitDelay?` `AckOnDisable` `LowLimit?` `HighLimit?` `Hysteresis` `AckAlarm` `EvState` `AckTrans` `ActDelayWr!` `EscDelayWr!` `PriorityWr!` `GroupWr!` `AckWr!` | `AlarmCondition` `IsAcked` `IsActive` `IsInactive` |
| ContradictionAlarm | Alarm when Control and Indication differ. | `Enable` `Control` `Indication` `Priority?` `Group?` `EntryDelay?` `ExitDelay?` `AckOnDisable` `AckAlarm` `EvState` `AckTrans` `ActDelayWr!` `EscDelayWr!` `PriorityWr!` `GroupWr!` `AckWr!` | `AlarmCondition` `IsAcked` `IsActive` `IsInactive` |
| DeviationAlarm | Alarm when Measurement is at least MaxDeviation from SetPoint. | `Enable` `SetPoint` `Measurement` `Priority?` `Group?` `EntryDelay?` `ExitDelay?` `AckOnDisable` `MaxDeviation` `Hysteresis` `AckAlarm` `EvState` `AckTrans` `ActDelayWr!` `EscDelayWr!` `PriorityWr!` `GroupWr!` `AckWr!` | `AlarmCondition` `IsAcked` `IsActive` `IsInactive` |
