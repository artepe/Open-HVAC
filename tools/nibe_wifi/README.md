# NIBE Service Pro · F1355 over Wi-Fi

An experimental Finnish-language desktop dashboard for one NIBE F1355 through a local NibeGW gateway. It starts in **Demo** with simulated F1355-28 measurements. No gateway is needed to try the controls. **Live Wi-Fi reads and writes have not been verified on a physical pump.**

## Run locally

From the repository root, start the browser version with Python 3.9 or later. It uses only the standard library.

```sh
python3 tools/nibe_wifi/server.py
```

The server listens on 127.0.0.1 and opens a browser. Keep the printed session URL private. Use Ctrl+C to stop the server.

For the Mac app, use macOS 13 or later with Xcode or Command Line Tools and a working `/usr/bin/python3`. Build locally and double-click the resulting app, or run both commands below.

```sh
tools/nibe_wifi/build_macos.sh
open "tools/nibe_wifi/dist/NIBE Service Pro.app"
```

The app bundles the dashboard, Python sources and register tables. It uses the Mac's Python and stops its local server when you quit.

## Connect a gateway

1. Use a commissioned [F1355 NibeGW installation](../../modules/nibe-f1355/README.md#installation) on a trusted LAN. Use only one MODBUS 40 responder on the bus. A passive sniffer or the pump's own Ethernet address cannot replace the gateway.
2. Set the gateway's UDP target to this computer's LAN address on port 9999. Stop other local listeners on that port. The gateway receives reads on UDP 9999 and writes on UDP 10000.
3. In **Yhteys**, enter the gateway's private IPv4 address and select **Kuuntele yhdyskäytävää**. Wait for the F1355 product announcement. A different model or a firmware change stops the session.
4. **Yleiskuva** shows temperatures, compressor states, trends and the latest alarm code from register 45001 when available. Automatic readings depend on the pump's LOG.SET selection. **Rekisterit** lets you search 67 entries, request individual reads and export the filtered rows to CSV. Values expire after 30 seconds.

## Change a setting

Open **Säädöt**, read the current value and select **Säädä**. Review the change under **Esikatsele**. Verify the pump and value on its display before confirming within 60 seconds.

| Register | Setting | Allowed value | Maximum change |
| --- | --- | --- | --- |
| 47007 | Heating curve S1 | 0–15 | 1 step |
| 47011 | Curve offset S1 | −10 to +10 | 2 steps |
| 47398 | Room sensor setpoint S1 | 5–30 °C | 2 °C |
| 47041 | Hot water comfort | Economy, Normal, Luxury, Smart Control | One selection |

The service checks limits and re-reads the current value before sending one write. It verifies the result by reading it back. A missing or mismatched result blocks further writes for the session. Check the pump before reconnecting. There are no automatic retries. **Muutosloki → Palauta** previews a reversal of a verified change and requires confirmation again.

## Data and tests

Changing connections clears the chart and on-screen journal. Demo changes stay in memory. Wi-Fi write attempts and outcomes include the gateway address, model, UTC time, register and raw values. They are stored in `~/Library/Application Support/NIBE Service Pro/changes.jsonl` on macOS and `~/.local/share/NIBE Service Pro/changes.jsonl` elsewhere.

The [Open-HVAC F1355 module](../../modules/nibe-f1355/README.md) provides the NibeGW protocol, register profile and write limits from [NIBE database 8238](https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf). The [passive F1355 capture](../../docs/NIBE_F1355_PASSIVE_RS485_RESEARCH.md) documents additional readings 43009 and 43091.

Run the hardware-free tests with the recorded frames, simulated UDP socket, in-memory pump and loopback HTTP server.

```sh
python3 -m unittest discover -s tests -p 'test_nibe_wifi*.py'
```
