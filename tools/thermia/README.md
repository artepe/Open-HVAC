# Thermia Mega

Records a Thermia Mega heat pump over Modbus TCP and makes a page about each alarm: what the pump was doing for 30 minutes before it and 15 minutes after it. It can also change a few settings, which is experimental.

**Status.** Tested on two real pumps, a Mega M with Genesis 12.1 and a Mega S with Genesis 9.01. Both have been read, and the heating curve has been changed on both. The Mega M answered at all 445 addresses of the Genesis 12 map, which also matches Thermia's manual row by row. The readings were made with earlier programs, and this newer recorder has so far been run against the simulated pump below.

![Report of a simulated alarm: compressor speed, inverter temperature and alarms before and after it](report.png)

## Try it without a pump

Python 3.10 or later is enough. Run these commands from the repository root. The first one starts a simulated pump that stops with an alarm after a minute.

```sh
python -m tools.thermia.simulator --alarm-after 60
```

Record it in a second terminal. Press Ctrl+C there after the alarm and make the page.

```sh
python -m tools.thermia record 127.0.0.1 demo.sqlite --port 15020
python -m tools.thermia report demo.sqlite demo.html --event 1
```

## Connect a pump

1. Connect the RJ45 port of the pump's display to your local network.
2. Open **Settings → BMS** on the display and choose Modbus **TCP/IP**. The factory setting is RTU. The port is 502.
3. Check the connection with the pump's IP address. This shows the software version and the active alarms.

```sh
python -m tools.thermia alarms 192.168.1.50
```

A pump with secondary units talks to them through the same RJ45 port. It needs a network switch, and Modbus needs a different port number from theirs.

Modbus has no password, so anyone in the same network can control the pump. Never open the port to the internet. On macOS, "No route to host" often means that the terminal lacks the **Local Network** permission.

## Record

```sh
python -m tools.thermia record 192.168.1.50 mega.sqlite
```

The compressor speed, the inverter temperature and the main alarms are read every 5 seconds. About 130 other points take turns, so each one is read every 5 to 6 minutes. When the sum alarm comes on, every other alarm input is read first, in less than a minute. A lost connection is recorded as an event, and the recorder connects again by itself.

The page about an alarm appears in `mega-reports/` 15 minutes after it. Recording takes about 13 MB a day. Ctrl+C stops it, and the same command continues in the same file.

A reading is what the pump reports. It does not prove that the sensor is installed or correct.

## Commands

| Command | What it does |
| --- | --- |
| `alarms HOST` | Shows the active alarms |
| `snapshot HOST` | Shows the main readings once |
| `record HOST FILE` | Records until Ctrl+C |
| `events FILE` | Lists the recorded alarms and lost connections |
| `report FILE PAGE [--event N]` | Makes a page about the whole recording or one event |
| `export FILE CSV [--event N]` | Saves the readings for a spreadsheet |
| `scan HOST FILE [--settings]` | Saves every address in the map, for example before a service visit |
| `compare OLD NEW` | Shows what differs between two scans |
| `catalog MAP [TEXT]` | Searches a register map without a pump |
| `settings HOST` | Shows the settings below and what they can be set to |
| `set HOST SETTING VALUE --expect NOW` | Changes one setting |

The register map (Genesis 10, 12, 14 or 17.1) is chosen by the pump's software version. For another version, such as Genesis 9, choose one with `--map`.

## Change a setting (experimental)

The heating curve has been changed on two real pumps. This command is new, so start with one small change and check it on the pump's display. Thermia's manual says that whoever controls the pump takes full responsibility for the consequences.

```sh
python -m tools.thermia settings 192.168.1.50
python -m tools.thermia set 192.168.1.50 comfort_wheel 21 --expect 20
```

`--expect` is the present value. If the pump has another one, nothing is written.

| Setting | Register | Range |
| --- | --- | --- |
| `comfort_wheel` | 40006 | 15–25 °C |
| `curve_1` to `curve_7`, the heating curve from the warmest to the coldest weather | 40007–40013 | 10–65 °C, between the points next to it and within the pump's own limits (40004 and 40005) |
| `heating_stop`, the outdoor temperature that ends the heating season | 40017 | 10–25 °C |
| `hot_water_start` | 40023 | 40–55 °C, at least 5 °C below the stop |
| `hot_water_stop` | 40024 | 45–60 °C, at least 5 °C above the start |

- Thermia's manual gives no limits for these settings. The temperatures in the table are this project's own.
- One change is at most 5 °C.
- Only Genesis 12 is accepted for now.
- The change is sent once with FC06, never repeated, and read back. If the result stays unknown, check the display before you try again.
- Every change is added to `thermia-writes.jsonl` before it is sent.

The operating mode, alarm reset, on/off settings, compressor gears, pump speeds and protection limits are left out on purpose.

## Sources

The register maps come from Thermia's manuals for [Genesis 10](https://www.tcmadmin.thermia.se/docroot/dokumentbank/Modbus%20protocol%20for%20Genesis%20platform%2010.pdf), [12](https://www.thermia.fi/media/70526/protocol_doc-00079973.pdf), [14](https://www.thermia.fi/media/mgxiv3f0/modbus_mega_genesis_14_x029058en.pdf) and [17.1](https://www.geotherma.be/wp-content/uploads/2026/02/Modbus-protocol-for-Genesis-platform-17.1-MEGA.pdf). `registers.json` has zero-based addresses: FC04 address 5 is register 30006 in the manual.

The manual for Genesis 12 prints two on/off settings of the current limiter with addresses 62 and 63 on page 9, and 60 and 61 on page 21. The map has 60 and 61, which match the register numbers on both pages.
