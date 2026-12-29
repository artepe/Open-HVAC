# Nelipiiri 3+1 on Ouflex, 29 December 2026

One bench Ouflex reported device 2.3.3, firmware 1.0.10 and platform 1.8.6.
The local application comprised four groups, 154 blocks and 882 pins. It used the
controller's own NTC10 inputs. All pump and valve requests terminated at internal
points. No block drove a physical output. This was a bench test with missing sensor
signals. No actuator, loaded circuit or temperature response was tested.

## Two serial masters

The generated empty Modbus device descriptors both selected serial port 02.
The first build (1.0.0) started and reported successful master initialization.
Earlier in the same log, the I/O stack failed to add the device from
`configurations/modbus2/DUMMY.txt` and the second master reported a
`ConfigureDevice` failure. Checking the final success line alone missed the fault.

The original empty descriptors had the following port identifiers, also present
in property 594 of the corresponding bus objects.

| Directory | Port field in the header | Bus property 594 |
| --- | --- | --- |
| `configurations/modbus` | `02` | 2 |
| `configurations/modbus2` | `03` | 3 |

Restoring the original pair and changing the application version to 1.0.1 left
the control graph and register map identical. On the next start the device-add
and configuration errors disappeared. A separate BACnet interface-name warning
remained. No external serial slaves or BACnet communication were tested.

The [base generator](../../../../tools/service_pro/service/ouflex_base.py) now
uses the same port numbers to create bus objects and empty headers. These
are serial interface identifiers. The Modbus TCP listening port stays unchanged.

## Measurements and requests

The three heating loops have separate five-point curves, summer cutoffs and
setback schedules. They share the outdoor temperature on UI1 (address 200).
The third supply input occupies the previously unused second return channel.
The DHW loop has a separate setpoint. For this bench application only, the
following addresses are zero-based, FC03, two words per signed 32-bit integer,
high word first. Divide the integer by ten, including for states and binary
values. All listed points are read-only through this map.

| Group | Input | Measured | Auto | Target | Valve request | Pump request | State |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PiiriL1, radiators | UI2 | 202 | 1000 | 274 | 1028 | 1030 | 1032 |
| PiiriL2, floor heating | UI5 | 208 | 1034 | 294 | 1062 | 1064 | 1066 |
| PiiriL3, heating | UI7 | 212 | 1068 | 1090 | 1096 | 1098 | 1100 |
| PiiriLV, DHW | UI8 | 214 | 1102 | 1106 | 1112 | 1114 | 1116 |

State values after scaling are 0 off, 1 water sensor fault, 2 overtemperature,
3 summer, 4 start delay, 5 regulating and 6 outdoor sensor fault.

On hardware, all five measurements read −50 °C and all four groups reported
state 1. Each valve and pump request was zero. The outdoor value suppressed all
three heating targets. The DHW target remained 56 °C even though regulation
was inhibited. Both the output and manual-mode registers read zero.
We read back 174 files. Only runtime log data and startup properties changed.
All 64 selected points agreed between the controller's object values and
Modbus TCP. Menu labels were read back through the object interface.

In a separate offline test at −10 °C outdoors with valid supply measurements,
the three heating targets were 54, 31 and 44 °C. With a fault on UI7, only
the third heating loop stopped. An outdoor fault inhibited the three heating
loops, leaving DHW independent. These cases used simulated inputs on a computer.
