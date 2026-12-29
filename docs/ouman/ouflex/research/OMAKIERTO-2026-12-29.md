# OmaKierto on the Ouflex bench, 29 December 2026

OmaKierto 0.6.0 calculates radiator and underfloor heating targets from simulated outdoor
temperature. It shares three test inputs with [Oma EK1 TESTI](OMA-EK1-2026-12-29.md).
Its two valve commands are internal values. EK1 keeps its own control logic and hot water
settings. This example is for a disconnected bench. It has no provisions for controlling
a real installation.

## Panel

Open **OmaKierto TESTI**. On an editable row, press OK, turn the dial and press OK again.
**Ulko (sim.)** changes outdoor temperature. **Käyrän siirto** shifts both curves by
−5 to +5 °C. **Kesäraja** sets the summer cutoff from 10 to 25 °C. The two **meno (sim.)**
rows set the simulated supply temperatures. Changes to outdoor and supply temperatures
also appear on the existing EK1 test page.

| Circuit | Target in °C, before limits | Limits | Simulated valve demand |
| --- | --- | --- | --- |
| Radiator | 43 − outdoor + shift | 22–60 °C | 10% per degree below target |
| Floor | 28 − 0.25 × outdoor + shift | 20–35 °C | 20% per degree below target |

Both demands are limited to 0–100%. When outdoor temperature reaches the summer cutoff
(default 18 °C), **Tila** changes to **Kesä** and both demands become zero. The targets
remain visible. There is no delay or hysteresis. The group runs once per second.

## Build and test offline

The [builder](../../../../tools/service_pro/service/ouflex_omakierto.py) accepts the specific
bench graphs from versions 0.4.0 and 0.5.0. With 0.5.0 it removes the Yövahti program,
its internal points, its action setting and the menu page and link. It leaves the other
18 groups in place. The application adds 16 blocks and 119 pins, two settings and 36
internal points. Only the five simulated settings are editable on the new page.

Run from the repository root. The first command uses synthetic data. The optional second
command requires a compatible, privately held application backup and a new output directory.

```sh
python3 -m pytest -q tools/service_pro/service/tests/test_ouflex_omakierto.py
python3 tools/service_pro/service/ouflex_omakierto.py /path/to/backup /private/output/Device
```

The builder creates local files only. Keep the backup and generated output private.
They include local settings, logs and device libraries. Neither the builder nor the
tests contact a controller. The existing [loader](../loader/README.md) handles bench
transfers separately.

## Results on this bench

The complete application passed 117 simulated operating points, including half-degree
steps from −30 through +25 °C. Both accepted input graphs produced the same program XML.
The 18 original EK1 groups retained their existing pin connections.

One upload returned status zero. The first update failed during unpacking. The log
repeatedly reported restoration of the previous application, but the same ZIP stayed
in the queue. Its downloaded bytes matched the local package. A complete read of the
old program confirmed 257 files with changes confined to a log and two moving-average
buffers. Attempts to clear this particular upload left the queue unchanged. A restart
request showed no observed outage in the first 212 seconds. Connectivity later dropped.
On reconnect a new startup log appeared and the controller consumed the queued package.
There was no second upload. The cause of the unpack failures and the trigger for the
restart are unknown. This sequence is an observation, not a recovery procedure.

The final log reported successful initialization. The counter advanced from 24 to 25.
The controller returned version 0.6.0, **OmaKierto TESTI** first, **Oma EK1 TESTI**
second and all ten new row labels. With outdoor temperature at −10 °C and simulated
water temperatures of 52 and 29 °C, the controller returned these readings.

| Curve shift | Radiator target | Floor target | Radiator demand | Floor demand |
| ---: | ---: | ---: | ---: | ---: |
| 0 °C | 53 °C | 30.5 °C | 10% | 30% |
| +1.5 °C | 54.5 °C | 32 °C | 25% | 60% |
| 0 °C restored | 53 °C | 30.5 °C | 10% | 30% |

The shift returned to zero in both stored copies. Only its last writer changed in the
analog table. A full readback found 257 files, 19 programs, 227 blocks, 2,211 pins and
1,504 objects. The game group, directory, page, action and internal points were absent.
The program XML, OmaKierto points, menus, Ethernet object, board and 299-row Modbus
map matched the build. Other differences were two logs, the two moving-average buffers,
alarm history formatting and startup properties 116 and 154.

All 16 physical output readings and manual flags were zero at the checks. The board
alarm was inactive. Five existing sensor faults remained on the disconnected bench.
No alarms were acknowledged. Summer cutoff was tested in simulation. Physical terminal
voltages and LCD rendering were outside this test.
