# Application base

An Ouflex application has two halves. One is the program: blocks, their points, settings, alarms and menus.
The other is the base, which a controller has before anyone programs it: the I/O card, network and
services, users, alarm routing, system menus and the Modbus map. The compiler used to copy the base from a factory
backup. [ouflex_base.py](../../../../tools/service_pro/service/ouflex_base.py) now writes it from named fields.

```sh
cd tools/service_pro/service
python3 -B ouflex_base.py                                       # a draft without any private file
python3 -B ouflex_base.py --backup "$DEVICE" --language fi      # with the settings of the user's own controller
```

The command prints what the base consists of and writes nothing.

## What the base needs from a backup

| Part | Objects | Where it comes from |
| --- | ---: | --- |
| Device object | 1 | Backup. It holds the identity and the start counter |
| Ethernet port, text messages, four users | 6 | Backup. Addresses, phone numbers and the PIN of the SIM card |
| Codes of the language, display and message services | 3 properties of each | Backup |
| System words of the display, such as the names of the weekdays | 1 page | Backup. The texts are the manufacturer's |
| I/O card: 19 inputs, 16 outputs and the fault alarm | 36 | Code |
| Serial ports, field buses, Modbus TCP server, BACnet and SNMP settings | 12 | Code |
| Language, display and message services without their codes | 3 | Code |
| Logs and the ten schedules of the alarm routing | 14 | Code |
| 24 menu pages and the list of units | 25 | Code, with our own texts in English and Finnish |
| 130 Modbus registers and 35 rows of the I/O card | – | Code |
| Block libraries | Only the used ones | Backup |

Without a backup the result is a draft. It runs in the simulation, its device object is called `Draft`, and the
[loader](../loader/README.md) refuses to send it.

## Evidence

| Level | What it covers |
| --- | --- |
| Physical controller | **Nothing of the base yet.** The controller has only started applications that stand on a copied factory base. Settings, internal points, program objects and menu pages from the same code [have run on one](BENCH.md#generated-parts-that-have-run-on-a-controller) |
| Original files | The Modbus map has the same 130 rows as the factory application and the I/O card the same 35 rows. All other objects have the same fields. The differences are listed below |
| Offline | The controller's own object code loads 98 of the 99 objects and saves them unchanged. The device object belongs to the main program and cannot be checked. Every reference leads to an object, and every page can be opened from the start page |
| Assumption | That the main program needs nothing more. Its code is not available here |

Differences from the factory application, all intended:

- The outputs are neutral: value 0 and no value at a higher priority than the default.
- Page names, menu texts and the names of the alarm receivers are our own. The Modbus unit ID can be at most 247.
- The row of the I/O card alarm shows property 662 like the alarm rows of EK1. The factory page shows 83.
- SNMP is off and has no receiver.
- Property 560 is 255 instead of the last writer.
- The BACnet object has the two empty text lists that the controller's own code adds.
- Eight empty pages and the point `BindingApplication.Binding_0.Mode` are missing. Nothing refers to them.

Nothing in the files refers to six objects of the base: the four logs, `SMSService` and `tcpclient`. They are kept
because the main program may look for them by itself.

## Numbers for an application

| Range | Use |
| --- | --- |
| Pages 0–99 | The base. The display starts from page 31 and text messages from page 32. Active alarms are on page 12 |
| Pages from 100 | The application |
| Registers 1–305 and 10000–13619 | The base. Date and time, commands, I/O points, the card alarm, and 362 registers for each routing schedule |
| Alarm 38600704, schedules 72155136–72155145 | The base |

`Package.build()` stops at a register or an ID that is used twice, at a page or a block that refers to a missing
object, at an unknown pin and at an empty display text.

The report also names every part that is larger than in the two original projects, such as a long display text or a page with many
rows. The controller may have a limit there that nobody has found yet. EK1 has 211 blocks in 18 groups, 299 Modbus rows and 71 menu pages.
Its longest display text is 38 bytes, menu label 67 and page title 27.

Each object class has its own folder. Points of the I/O card, analog and on/off values and the schedules that control blocks are in
`processobjects`. Until 29 December our values went to `configurationobjects`, which no original project does. A comparison of all
folders with the originals now belongs to the private tests.
