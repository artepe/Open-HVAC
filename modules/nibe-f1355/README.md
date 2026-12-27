# OpenHVAC NIBE F1355

A local reader and an experimental settings tool for ESP32 + RS485 + NibeGW. Requires Python 3.9 or later. The driver uses the standard library. The register profile contains 47 points selected from the shared F1355 source table. Test the driver and the included 20-slot LOG.SET on a physical F1355 before production use.

## Installation

1. Use a separately powered ESP32–RS485 gateway that suits the F1355 accessory bus. The [Waveshare ESP32-S3-RS485-CAN example](https://github.com/beolink/Nibe-F-series-ModbusAdapter/tree/01f8f22314367ec8005ea21d12f5b5075e6cbbf0) is a starting point. The wiring diagram for this pump is in [the F1355 section of the NIBE MODBUS 40 installer manual](https://professional.nibe.eu/document/Asennusohjeet/031725-9.pdf#page=10). It shows terminal AA101-X10:7–10. The F1145/F1255 terminal numbers in the example project apply to other models. An installer connects the unit with the power off and checks the A/B pair, isolation and bus termination against the diagram.
2. At a time agreed for commissioning, enable MODBUS 40 in menu 5.2.4 and check that the gateway acknowledges its messages. An accessory that does not work can cause a communication alarm. Use one MODBUS 40 responder on the bus.
3. Set a static UDP target on the gateway. Add the `target` below under your existing `nibegw.udp` section and replace the example receiver address. Restrict network access to the ESP's UDP ports 9999 and 10000, also within the same L2 network. Keep the ESP's traffic to the receiver's UDP port 9999 open. The ESPHome component also uses the socket of the read port as the source port of its transmissions. [Gateway source code](https://github.com/elupus/esphome-nibe/blob/7743f16123e92aaf0723b845fb8293146e596680/components/nibegw/NibeGwComponent.cpp)

   ```yaml
   nibegw:
     udp:
       target:
         - ip: 192.0.2.20
           port: 9999
   ```
4. Use an existing LOG.SET selection, or load the module's `LOG.SET` from a USB stick during an approved commissioning. Record the old selection before you replace it. The NIBE manual describes USB menu 7.2 and the 20-slot limit. The included selection favours temperatures, the states of both compressors, degree minutes and the most severe alarm. Operating hours, starts, the other pump speeds, settings and energy meters need a different LOG.SET selection. A 32-bit value takes two slots. [LOG.SET file format and commissioning](https://github.com/beolink/Nibe-F-series-ModbusAdapter/blob/01f8f22314367ec8005ea21d12f5b5075e6cbbf0/docs/logset.md)

## Usage

Run the commands in `modules/nibe-f1355` and replace the example gateway address. `--bind` can limit listening to one address of the receiver.

```bash
python3 nibe_live.py --gateway 192.0.2.10 --once
python3 nibe_live.py --gateway 192.0.2.10 --terminal --csv nibe-readings.csv
python3 nibe_live.py --gateway 192.0.2.10 > samples.jsonl
python3 -m unittest -v
```

The model is identified from the product information message sent by the configured gateway. If that message is missing, use `--assume-f1355` only after you have checked the model on the display. The default timeout is 30 seconds, measured from the latest usable sample. Product information from another model stops the program. The message uses an XOR checksum instead of a CRC. The driver checks the frame before it decodes the points and requires both words of a 32-bit value in the same message.

The driver receives UDP packets from one configured source address. A JSONL line describes one received sample and contains the model, the source of the identification, the firmware field, the timestamp and the points. The CSV gets one row per point. The points' `key`, `entity_type`, `device_class`, `state_class`, `unit` and `status` can be mapped to Home Assistant sensor entities. Build a permanent `unique_id` from an installation-specific device ID and the point key. Convert binary values to the states `on` and `off`, and set `null` values and expired points to `unavailable`. The JSON contains the time of reception, which can be used to judge expiry. This module provides the entity metadata and a JSONL source. Creating the Home Assistant sensors and the transport (for example MQTT) belong to the application that uses it.

## Python SCADA

```bash
python3 nibe_live.py --gateway 192.0.2.10 --scada --timeout 15 --csv nibe-readings.csv
```

The live monitor runs in an interactive terminal. It shows the latest received points, the age of the values, the data quality, the source of the model identification and the firmware field. In the monitor, `--timeout` is the freshness limit in seconds. During an outage the view marks the points as stale and keeps listening to UDP. CSV recording is optional. The monitor needs a NibeGW that is already in use and sends the F1355 LOG.SET tables to the receiver.

The 47 selected points were checked against the IDs, types, factors and units of the manufacturer's F1355 database 8238. The manufacturer's public table contains 1,556 IDs. A test run showed the monitor working with synthetic UDP frames, including an outage and a recovery. Measurements from a physical F1355 are waiting for a gateway. [NIBE F1355 database 8238](https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf)

## Changing settings (experimental)

`nibe_write.py` changes one allowed setting through the NibeGW gateway. The allowed registers, limits and enum values are in `writable.json`. They were taken from the register export of NIBE's F1355 database 8238. The enum values come from the register descriptions when the export has no min/max (for example Temporary Lux 48132). The list contains only 8-bit and 16-bit settings. The word order of 32-bit values varies between models, so they are not written.

| Register | Setting | Allowed values |
|---|---|---|
| 47007 | Heat curve S1 | 0–15, change of at most 1 |
| 47011 / 47010 | Heat offset S1 / S2 | −10…10, change of at most 2 |
| 47015 / 47019 | Min / max supply S1 | 5–70 / 5–80 °C, change of at most 5 °C |
| 47020–47026 | Own heating curve P7–P1 | 5–80 °C, change of at most 3 °C |
| 47398 / 47394 | Room setpoint S1 / use room sensor | 5–30 °C (change of at most 2 °C) / 0–1 |
| 47041 | Hot water comfort mode | 0 economy, 1 normal, 2 luxury, 4 Smart Control |
| 48132 | Temporary lux | 0 off, 1 = 3 h, 2 = 6 h, 3 = 12 h, 4 one-time increase |
| 47137 | Operational mode | 0 auto, 1 manual, 2 additional heat only |
| 48043 | Holiday | 0 off, 10 on |
| 47050 / 47051 | Periodic hot water / interval | 0–1 / 1–90 days |

Allowing heating and additional heat (47370/47371) and the cooling and pool settings are left out on purpose.

```bash
python3 nibe_write.py --gateway 192.0.2.10 --list
python3 nibe_write.py --gateway 192.0.2.10 --register 47011 --expect 0 --value -1
python3 nibe_write.py --gateway 192.0.2.10 --register 47011 --expect 0 --value -1 --apply --audit nibe-write.jsonl
```

How the tool works:
- By default it only reads the current value and shows the planned change.
- `--expect` is the current value, checked on the display. If the pump's value differs from it, nothing is written.
- `--apply` also requires typing the word `APPLY`. The value is read again just before the write.
- After the write the value is read back, and the tool prints the restore command.
- Cross-checks: the minimum supply (47015) must be lower than the maximum (47019), and the points of the own curve must not rise from P1 to P7. The tool reads the values to compare from the pump before the write.
- `--site-min` and `--site-max` limit numeric values to the range approved for the site.
- Before each request the tool discards old replies waiting in the queue. A write acknowledgement has no register number, so a late acknowledgement could otherwise be mistaken for the reply to a new write.
- The audit log (`--audit`) records the read, the write, the readback and the outcome, including failures.

| Exit code | Meaning |
|---|---|
| 0 | The preview or the write succeeded and the value read back correctly |
| 2 | A check prevented the write. Nothing was written. |
| 3 | No answer came after the write request. The write may have happened. Check the value on the display before you try again, because the tool does not retry automatically. |
| 4 | The pump rejected the write |
| 5 | The value read back differs from the value written |
| 6 | The pump did not answer the read before the write. Nothing was written. |
| 7 | The local UDP port is in use |

The gateway sends the replies to port 9999 of the receiver, which `nibe_live.py` also uses. Stop the reader for the duration of the write, or use `--listen-port` if the gateway is configured to reply to another port.

The protocol was implemented from the public NibeGW description: read `C0 69`, write `C0 6B`, replies `0x6A` and `0x6C`. The XOR checksum of a request includes the start byte C0. The checksum of a reply does not include the start byte 5C. The tests (`test_nibe_control.py`) use published byte vectors and a simulated pump. On a physical F1355, the heat curve (47007) has earlier been changed from 6 to 7 and restored over the USB route ([NIBE Direct USB](../development/nibe-direct-usb/README.md)). **Writing with this NibeGW tool has not been recorded as tested on a physical pump.** The pump answers only when it polls the MODBUS 40 accessory, so an answer can take seconds (the default timeout is 10 s). When the gateway is removed, turn MODBUS 40 off in menu 5.2.4 of the pump so that it does not raise an alarm about the missing accessory.

[NibeGW protocol description](https://github.com/elupus/esphome-nibe) · [Home Assistant NIBE integration](https://www.home-assistant.io/integrations/nibe_heatpump/) · [NIBE F1355 database 8238](https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf)
