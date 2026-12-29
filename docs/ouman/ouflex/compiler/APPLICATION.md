# A whole application from one design

[ouflex_app.py](../../../../tools/service_pro/service/ouflex_app.py) compiles a complete Ouflex application from a
JSON file: settings, sensors, function blocks, alarms, time programs, menus and the Modbus map. It is schema 3 of
the compiler. The example is a [heat distribution centre with three circuits](three-circuits.json).

**No application of this kind has run on a controller. All sensors and outputs are internal points, and the
compiler refuses a design that switches a physical channel on.**

```sh
cd tools/service_pro/service
design=../../../docs/ouman/ouflex/compiler/three-circuits.json
python3 -B ouflex_app.py check "$design"                                   # all problems, or what the design becomes
python3 -B ouflex_app.py run "$design" --seconds 600 --every 60 --set Outdoor=-10 --show L1Setpoint
python3 -B ouflex_plant.py "$design" --outdoor -10 --minutes 30            # with a simulated heat distribution centre
python3 -B ouflex_app.py compile "$design" "$BACKUP" "$OUTPUT" --libraries "$EK1" --words "$EK1" --language fi
```

Only `compile` needs private files. The settings of the controller come from `$BACKUP`, a `Device` folder of the
same controller. The block libraries come from the backup or from `--libraries`, and the display language from `--words`.
Keep the result private.

## The design file

Everything has a name, and names replace object IDs. Texts are written `English|Finnish`.

| Section | Content |
| --- | --- |
| `sensors` | Internal input points with a planned `channel` and `signal`. `enabled` must be false |
| `settings` | Values that the user can change and the controller keeps. A setting is preliminary until it has `"preliminary": false`, and `note` tells where the value comes from |
| `values`, `outputs` | Points that show the result of a block, named in `from`. Outputs also have a planned channel |
| `schedules` | On/off programs: `["mon-fri", "22:00", true]`. Days are `mon`…`sun`, ranges and `daily` |
| `alarms` | Alarms of any on/off value with `entry` and `exit` delays, `priority` 1–5 and `group` 1–10 |
| `groups` | Program groups with an `interval` and their `blocks`: `name`, `type` and `inputs`, for alarm blocks also `alarm` |
| `pages` | Menu pages. A row is the name of a point or an alarm, `{"page": …}`, `{"curve": …}` or a heading |

An input of a block is one of these:

| Form | Meaning |
| --- | --- |
| `"Outdoor"` | A point |
| `"L1Curve.CurveOut"` | The output of a block |
| `"~L1Motor.Output"` | The output from the previous round. This breaks a loop on purpose |
| `16`, `true` | A constant |

The compiler works out the rest:

- **Order.** Every block runs after the blocks whose results it uses. A loop without `~` is an error that names the blocks.
  A result from another group is the one of that group's last round, and the report lists all such inputs.
- **Checks.** Unknown names with a suggestion, numbers against on/off values, two sources for one point, limits,
  channels planned twice, drive times that can become zero. All problems are listed at once with their place.
- **Constants.** Every input that a block needs gets a point, also when the design leaves it at its default. The original projects
  do the same. The report lists these defaults.
- **Alarms.** An alarm block gets its alarm object, the seven connections to it and a settings page.
- **Menus.** Pages that no other page links to are opened from the start page. Each schedule has its page. Simulated
  sensors and unconnected outputs are listed under **Points**.
- **Modbus.** Sensors begin at register 1000, settings at 2000, values at 3000, outputs at 4000, alarms at 5000 and
  schedules at 14000. A point takes two registers, so adding points to the end of a section does not move the others. `register`
  fixes an address.

## The three circuits

| | L1 radiators | L2 floor heating | LV hot water |
| --- | --- | --- | --- |
| Setpoint | Curve of five points, night drop, shift, room compensation, limits | Curve of five points, night drop, shift, limits | 58 °C |
| Control | PI, 0–100 % on AO 1 | PI, 0–100 % on AO 2 | PI five times a second, 0–100 % on AO 3 |
| Pump | During the season and 5 min after it, one minute of exercise every Monday | The same. Stops when the floor is too hot | Always, or off |
| Supply sensor fails | Valve keeps its position | Valve keeps its position | Valve closes |
| Too hot | – | Valve closes and pump stops at 45 °C or from the safety thermostat | Valve closes at 75 °C |
| Alarms | Pump, deviation, freezing, pressure, sensor | The same and overheating | Pump, too hot, too cold, circulation, sensor, overheating |

Common parts are the outdoor filter, the heating season with a manual choice, the value that is used when the outdoor
sensor fails, and one output for all alarms.

- Hot water has the plain `Pid` block and not the manufacturer's `HW_Pid`, because `Pid` has an exact simulation model.
- The valves stay closed for the first 15 s. The upper limit of the controller is zero until then and in summer. `Pid` would
  otherwise [integrate over the pause](BLOCKS.md#behaviour-that-matters-when-an-application-is-designed) and open the valve at once.

**All 60 settings and both schedules are preliminary.** Each one has a note in the design. The controller settings
were tuned on the simulated plant only, and the temperatures are typical values, not the design of any building. The program does not
replace a safety thermostat, a safety valve or any other protection of a real installation.

### Behaviour on the simulated plant

[ouflex_plant.py](../../../../tools/service_pro/service/ouflex_plant.py) is an energy balance with heat exchangers, valves,
pumps, radiators, a floor and rooms. Its numbers are round and describe no real building.

| Trial at −10 °C outside | Result |
| --- | --- |
| Start with closed valves | L1 within 1 °C of 50 °C after 5 min, L2 within 1 °C of 33 °C after 9 min |
| L1 setpoint 5 °C up and down | Within 1 °C after about 2 min, at most 0.5 °C over |
| Hot water use 0 → 0.1 → 0.3 → 0.6 → 0.15 kg/s | Between 52 and 67 °C, back at 58 °C within 2–3 min |
| Hot water use from 0 to 0.6 kg/s at once | Dips to 37 °C, back at 58 °C within 3 min |
| Hot water use from 0.6 kg/s to 0 at once | Peak 70 °C |

The tests in `tests/test_ouflex_app.py` also cover: start, night drop, room compensation, summer and pump exercise, pump fault, sensor faults,
overheating, safety thermostat, low pressure, freezing, a break in district heating and the acknowledgement of an alarm.

## Evidence

| Level | What it covers |
| --- | --- |
| Physical controller | Nothing of this application. Smaller internal applications have run: [InternalSum](BENCH.md), and in separate bench tests on 29 December two groups with six arithmetic and comparison blocks, five settings and menu pages. [Their settings, points, program objects and pages](BENCH.md#generated-parts-that-have-run-on-a-controller) came from the same code |
| Original files | All 23 block types, the kinds of connections, alarm rules, menu rows, constants, program intervals and folders occur in the EK1 project, with the exceptions below. No text, page or group is larger than in EK1 |
| Offline | The controller's own object code loads all objects but the device object, and saves them unchanged. Only a schedule fills in its present value. The user's own block libraries and our models give the same value at every point in three minutes of closed loop |
| Assumption | See the list below |

What the original projects do not have, or what is not known:

- A block result goes straight to an on/off value of class 5, and Modbus reads it there. The originals use an internal point
  or a relay. The controller's object code accepts such a write.
- An alarm message shows an analog or on/off value. In the originals it shows a sensor or a relay.
- `ManualOn` of `MotorDriverV`, `Enable` of `OnOffDelay` and one `Hold` of `Pid` have no source. They are optional, and the originals leave
  many other inputs without a source, but not these.
- The order in which the controller runs groups that are due at the same moment. The simulation uses the order of the file.
- How long one round takes, and what happens when it takes too long.
- How often the main program works out a schedule.
- Whether the display shows all rows as intended, such as the curve page with our texts.
