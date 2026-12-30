# Ouman C203 1.5.4 · Modbus RTU

A second path over the controller's COM5 Mini USB service interface is in [USB.md](USB.md).

Read a C203 from a Mac using either a USB–RS485 adapter with automatic direction control or a Waveshare ESP32-S3-Relay-1CH running the included USB bridge. The optional Service Pro view adds a quick read, a full snapshot, filterable readings, protocol counters and CSV and JSON export. Reads use FC03. Settings are changed with FC16 (see [Change settings](#change-settings)). Opening a saved snapshot requires no hardware.

## Connection

The tested installation used the C203 COM2 bus on terminals 22 and 23 with slave address 10 at 9600 baud, 8N1. Verify the panel settings, terminal markings and application version. Use a single Modbus master on the segment. Close other serial tools before opening the adapter.

The ESP32 bridge exposes a USB serial console at 115200 baud. Its RS485 side runs at 9600 baud, with TX on GPIO17, RX on GPIO18 and direction on GPIO21. It starts and returns to receive mode. The console checks the transmitted bytes and reports UART faults. The firmware in this directory implements `READ` (FC01–04) and `WRITE` (FC16, one to four registers). Build it with Arduino CLI, Espressif core 3.3.12 and the board options in [firmware/build.sh](firmware/build.sh). The host expects bridge version 20261215.4; reflash a bridge running 20261215.3. The second transport uses a conventional USB–RS485 adapter at 9600 baud directly.

Check the connection on the C203 panel before assigning units. The application version determines the register layout. Ouflex platform and display versions are separate.

| Point | Document register | FC03 offset | Format |
| --- | ---: | ---: | --- |
| Outdoor | 201 | 200 | S32 / 10 °C |
| L1 supply | 203 | 202 | S32 / 10 °C |
| L1 return | 205 | 204 | S32 / 10 °C |
| L2 supply | 209 | 208 | S32 / 10 °C |
| L2 return | 211 | 210 | S32 / 10 °C |
| DHW supply | 215 | 214 | S32 / 10 °C |
| DHW circulation | 217 | 216 | S32 / 10 °C |

The document uses one-based addresses. The transport subtracts one exactly once. Each listed temperature occupies two 16-bit words, high word first. The reader uses the signed 32-bit value with one decimal place. Circuit status at registers 262, 278 and 541 takes precedence over temperature labels for disabled loops. Raw words remain visible. C203 3.0.10 uses a different temperature layout.

## Get the version-specific map

Use Python 3.9 or later and pyserial 3.5. Run the following in `tools/service_pro/c203`. The manufacturer publishes the [RTU points](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/C203_1.5.4_RTU.xml), [Ounet definitions](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/C203_1.5.4_Ounet_en-GB.xml) and [PDF](https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154/C203_1.5.4_Modbus_en.pdf). The importer cross-checks both XML files and adds the clock and schedule entries from Ounet. For the six consecutive clock registers the reader follows the XML U16 layout, confirmed by a physical date and time read. The PDF labels those entries S32.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyserial==3.5
base=https://ouflextool.ouman.net/downloads/DeviceTemplates/Ouman/C203/v154
curl -fLSO "$base/C203_1.5.4_RTU.xml"
curl -fLSO "$base/C203_1.5.4_Ounet_en-GB.xml"
.venv/bin/python c203_map.py . c203.json
.venv/bin/python -m serial.tools.list_ports -v
```

## Read from the command line

Replace the example port with your listed USB device. The host checks the USB device type, bridge handshake where applicable, unit, function, length and CRC. A timeout, malformed frame or CRC error ends the session. A Modbus exception is retained for the affected point. Failed groups are divided along point boundaries to preserve readable neighbours.

```sh
.venv/bin/python check_device.py --map-dir . --output "$HOME/C203-local" --port /dev/cu.usbmodemXXXX --unit 10
.venv/bin/python check_device.py --map-dir . --output "$HOME/C203-local" --port /dev/cu.usbmodemXXXX --unit 10 --all
```

The output folder contains C203/quick.json, C203/all.json and the latest attempt in C203/latest.json. Keep operational data private. The full read takes about 100 seconds. Each row has its own timestamp.

## Add to Service Pro Studio on macOS

This add-on expects a local Studio build (0.8 or later) with the EH-800 view and its embedded Python runtime. It creates a new, ad-hoc signed app and uses its own Application Support directory. The original bundle is left intact. When building with the matching Studio Swift sources, append `--swift /path/to/tools/service_pro/macos` to open the Service Pro window first. Otherwise open the Service Pro window from Studio.

```sh
.venv/bin/python build_app.py "$HOME/Desktop/OpenHVAC Service Pro Studio.app" "$HOME/Desktop/OpenHVAC Service Pro C203.app" .
```

Select **C203 · Modbus RTU**. Refresh the port list after plugging in. **Read measurements** reads the 15-point overview. **Read all 764 points** captures all mapped values. **Open full-map snapshot** restores the last full snapshot. Filters affect the table. Both export buttons use the complete displayed snapshot.

## Change settings

The map marks 360 points as writable: 297 numeric settings (Ounet point type 13, with the vendor's minimum and maximum) and 63 selections (point type 12, enumerated, for example control modes). Measurements, outputs, alarms, the clock and schedules are not writable here.

In Service Pro, writable rows show a **Change** button after a read. It opens a field in the row. Enter the new value, choose **Write** and confirm. From Python:

```python
from c203_rtu import Reader, ports, set_point
import json
points = {p["address"]: p for p in json.load(open("c203.json"))["points"]}
device = next(d for d in ports() if d["port"] == "/dev/cu.usbmodemXXXX")
with Reader(device, 10) as bus:
    set_point(bus, points[720], 1.5, expected=0.0)   # L2 parallel shift 0.0 -> 1.5 °C
```

`set_point` checks the value against the map limits or enumeration, reads the register and stops if it differs from `expected`, writes once with FC16 (both words of an S32 in one request) and reads the register back. The readback decides the result, also when the acknowledgement was lost. If the readback fails too, the function raises an error: read the point before trying again. There is no automatic rollback.

Service Pro adds every write to `C203/writes.jsonl` before it is sent, with the result `unknown`, and again under the same `id` when the readback has settled it. If the log cannot be written, nothing is sent.

## Validation

One C203 application 1.5.4 on Ouflex 4.3.4 was tested over the ESP32-S3 bridge. The map contains 743 RTU points, six clock entries and 15 schedule entries. The nine 120-word calendar arrays each require a single request starting at the array base. Starting a subsequent request inside an array yielded exception 0x13. An aligned full pass returned 763 of 764 points, covering 2,249 of 2,250 words in 126 requests without a timeout or CRC failure. Register 1404 (UI13 manual status, offset 1403) returned 0x13. The reader preserves the exception and leaves its value empty. Command-only alarm acknowledgement fields are outside the readable point map.

The direct USB–RS485 transport has synthetic tests. The ESP32 path was tested on hardware. Run `python3 -m unittest discover -s tests -p test_c203_rtu.py` from the repository root to exercise the protocol and map logic without a controller.
