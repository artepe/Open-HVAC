# CTC heat pumps

Reads a CTC heat pump over Modbus TCP: temperatures, status, alarms, running time and energy. It works in [Home Assistant](../../docs/HOME_ASSISTANT.md#ctc) and on the command line. It can also change a few settings, which is experimental.

**Status.** Not tested on a real heat pump yet. The registers come from CTC's own document, and everything has been run against the simulated pump below. If you have a CTC heat pump, [your report](#report-your-heat-pump) is what this tool needs most.

## Try it without a heat pump

Python 3.10 or later is enough. Run these commands from the repository root, the second one in another terminal.

```sh
python -m tools.ctc.simulator --alarm
python -m tools.ctc snapshot 127.0.0.1 --port 15021
```

## Connect a heat pump

CTC's document covers EcoHeat 400, EcoZenith i250, GSi and GS, EcoZenith i350 and EcoVent i350F, EcoZenith i550, EcoPart 6xx M and Pro, and EcoLogic M, L and S. The display itself tells which registers it uses, so other models may work too. Only displays with three ports have Modbus TCP.

1. Connect port 2 of the display, the Ethernet port, to your local network as shown in the manual of the heat pump.
2. On the display, open **Installer → Define → Communication** and set **Web** to **Yes**.
3. Open **Installer → Define → Remote Control** and set **Ethernet** to **Modbus TCP**.
4. Check the port and the address in **Installer → Settings → Communication → BMS**. They are 502 and 1 by default.
5. Read the heat pump with its IP address and compare the values with the display.

```sh
python -m tools.ctc snapshot 192.168.1.50
```

Modbus has no password, so anyone in the same network can control the heat pump. Never open the port to the internet. On macOS, "No route to host" often means that the terminal lacks the **Local Network** permission.

## Commands

| Command | What it does |
| --- | --- |
| `snapshot HOST` | Shows the readings that are in use |
| `alarms HOST` | Shows the active alarms and information texts |
| `settings HOST` | Shows the settings that are in use and what they can be set to |
| `set HOST SETTING VALUE --expect NOW` | Changes one setting |
| `scan HOST FILE` | Saves every register in the list as the display gives it |
| `catalog [TEXT]` | Searches the register list without a heat pump |

## Change a setting (experimental)

> CTC: "These parameters must not be changed a lot of times. If you do so you risk breaking the controller of the heat pump installation. There is a limit to the amount of write cycles!"

So use this for occasional changes only, not for example to follow the price of electricity every hour. Start with one small change and check it on the display.

```sh
python -m tools.ctc settings 192.168.1.50
python -m tools.ctc set 192.168.1.50 hs1_inclination 46 --expect 45
```

`--expect` is the present value. If the heat pump has another one, nothing is written.

| Setting | Limits |
| --- | --- |
| `hot_water_mode` | Economy, Normal or Comfort |
| `hot_water_outlet`, hot water temperature at the tap | 38–65 °C |
| `extra_hot_water` | 0–10 hours |
| `vacation_days`, which also stops the heating of hot water | 0–300 days |
| `hs1_program` | Economy, Normal, Comfort or Custom |
| `hs1_room_setting` | 10–30 °C * |
| `hs1_inclination`, the flow temperature when it is −15 °C outdoors | 25–85 °C |
| `hs1_adjustment`, moves the whole heating curve | −20…20 °C |
| `hs1_heating_off`, the outdoor temperature that ends heating | 2–30 °C |
| `hs1_night_room`, how much the room temperature is lowered at night | −10…0 °C * |
| `hs1_night_flow`, the same for the flow temperature when there is no room sensor | −20…0 °C * |

The settings that begin with `hs1` are for heating system 1. Systems 2 to 4 have the same ones.

- The limits are from CTC's manuals, except the ones with a star, which are this project's own.
- The heat pump also gives its own limits and step for each setting. They are read before every change and apply as well.
- A setting that the display does not use cannot be changed.
- The change is sent once with FC16, never repeated, and read back. If the result stays unknown, check the display before you try again.
- Every change is added to `ctc-writes.jsonl` before it is sent.

Blocking the heat pump, turning heating off, compressor speed, flow limits, the immersion heater, cooling and solar settings are left out on purpose. CTC also has write-only registers 1000–1033 and 1100, which can be written freely but must be repeated every five minutes. They are not used here, because the result cannot be read back.

## Report your heat pump

Save a scan and attach it to a [new issue](https://github.com/artepe/Open-HVAC/issues/new/choose). Tell the model, the software version of the display, and whether the readings match the display. The file has only register values, no serial number or address.

```sh
python -m tools.ctc scan 192.168.1.50 scan.json
```

## Sources

- [CTC BMS, 16260016-3](https://ctc.se/file-download/8d8da8b1da79dae7a2f41a08c712f910.pdf), 2026-02-02: the registers, their factors, signs and products, the limits, the alarms and the warning above.
- CTC's manuals (in Swedish) for [EcoZenith i360](https://ctc.se/file-download/42f2ba10bbb31e9c751cc3fcaee44173.pdf), [EcoPart i600M](https://ctc.se/file-download/a523fc6e5afcd6a5283cc4b690c31f5b.pdf) and [EcoLogic S](https://ctc.se/file-download/9a8c569466e3e0d95af5616b95a16287.pdf), and the older one for EcoZenith i250: the menus, the default port and address, units, limits and the names of the alarm codes.

`ctc_bms.csv` has 555 registers. The names and keys are ours. The limits of a setting and the bit that tells if a register is in use are calculated from its number, and the result matches all 568 rows with a number in CTC's table.

- CTC gives no unit for the high and low pressure, so they are shown without one.
- CTC's list marks the energy of the immersion heater (62191) as signed. It is read as unsigned here, because the list also says that its upper half (62329) increases when it reaches 65535.
