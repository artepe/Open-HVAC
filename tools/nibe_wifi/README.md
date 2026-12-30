# NIBE Service Pro · S1255 and F1355

An experimental Finnish-language dashboard for one NIBE S1255 over Modbus TCP or an F1355 through a NibeGW gateway. The Mac app opens in S1255 demo mode. The browser command starts in F1355 demo mode. Switch simulators under **Yhteys**. **Live reads and writes have not been verified on a physical pump.**

## Using the dashboard

The overview labels simulated readings. On **Rekisterit**, press ⌘F to search by name, number or unit. Separate words with spaces to match several fields. Use **Näytä** to zoom in or out. If the first status request fails, **Yritä uudelleen** asks for status again. When the dashboard loses contact, it clears current readings and disables edits until it has a new status. A command with an unknown outcome is never replayed automatically.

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

An optional browser test uses Node.js, `playwright-core` and Chromium. Run `node tools/nibe_wifi/test_dashboard.cjs` with `CHROME_PATH` set to the browser executable or use Playwright's installed Chromium. Set `PYTHON` to choose a Python interpreter. The test starts the S1255 simulator on loopback and checks recovery, search, mobile widths and loss of contact.

The app bundles the dashboard, Python sources and register tables. It uses the Mac's Python and stops its local server when you quit.

## S1255 · Modbus TCP

The S1255-12 R EM is the intended model for this profile. Use the pump's own
network connection. Check menu 7.5.9 and export its registers to USB before
commissioning. Compare the readings with the operating information on the panel.
The model is selected manually. A Modbus response cannot identify the pump.

1. With the owner's agreement, use a trusted LAN or a private VPN route to the
   individual pump. Restrict access to its address and TCP port 502.
   Never forward Modbus to the public Internet. The app does not set up a VPN.
2. Select **Yhteys → S1255 · Modbus TCP**. Enter the private IPv4 address
   and confirm the unit ID. The default is 1. Start with **Yhdistä lukutilassa**.
   Check for overlapping address ranges before connecting to a remote site.
3. Five readings are requested on connection. **Päivitä** requests those
   measurements and compressor and pump states. The app makes no periodic
   Modbus requests. **Rekisterit** lists 28 selected points, including the
   function code to distinguish the input and holding register spaces.
4. With permission to adjust the actual pump, check the model, register list
   and destination on site, then opt into changes for this session. A lost
   read connection clears the write permission. Reconnect after inspecting
   any uncertain result. Test locally before relying on remote control.

| Holding register | S1255 setting | App limits |
| --- | --- | --- |
| 26 | Heating curve | 0–15, one step per write |
| 30 | Curve offset | −10 to +10, one step per write |
| 56 | Hot water demand | 0 small, 1 medium, 2 large, 4 smart control |

Measurements use FC04, holding register reads use FC03 and one confirmed
write uses FC06 with a separate readback. See [NIBE Modbus S-Series, pages 7
and 12](https://installer.nibe.eu/download/18.47aa975e18a8b43315f342c/1696946129027/Modbus%20S-Series.pdf)
and the [S1255 installer manual](https://installer.nibe.eu/download/18.69d23679185eaf109d92e21/1676544182520/S1255-IHB-631735-2.pdf#page=64).

## S1255 · Phone via Tailscale (Mac app)

Keep the Mac awake, with access to the authorized pump. If the Mac is off site,
arrange a [subnet route](https://tailscale.com/docs/features/subnet-routers)
on the customer network limited to the pump IP and grant only the Mac TCP 502.
Check **Tarkista verkon reitti**. A tunnel interface alone does not identify a site.
The phone does not need Modbus access. Do not expose port 502 publicly.

1. Connect the Mac and your phone to Tailscale. Try **S1255-demo** first.
2. On the Mac open **Yhteys → Puhelinyhteys → Hae puhelimet** and choose your device.
3. Leave read-only selected for commissioning. Writes need permission on the Mac
   and a second opt-in for the phone. Select **Luo QR-koodi** and scan privately.
4. The phone uses HTTP inside the encrypted Tailscale tunnel to a temporary port on
   the Mac. The tailnet must permit this connection. The app checks peer IPv4,
   session secret and current station. Scan again if the page is reloaded.
5. Use **Sulje puhelinyhteys** to revoke. Changing pumps, quitting the app or
   reaching 30 minutes ends sharing. An already dispatched write may still finish.

## F1355 · Connect a gateway

1. Use a commissioned [F1355 NibeGW installation](../../modules/nibe-f1355/README.md#installation) on a trusted LAN. Use only one MODBUS 40 responder on the bus. A passive sniffer or the pump's own Ethernet address cannot replace the gateway.
2. Set the gateway's UDP target to this computer's LAN address on port 9999. Stop other local listeners on that port. The gateway receives reads on UDP 9999 and writes on UDP 10000.
3. In **Yhteys**, enter the gateway's private IPv4 address and select **Kuuntele yhdyskäytävää**. Wait for the F1355 product announcement. A different model or a firmware change stops the session.
4. **Yleiskuva** shows temperatures, compressor states, trends and the latest alarm code from register 45001 when available. Automatic readings depend on the pump's LOG.SET selection. **Rekisterit** lets you search 67 entries, request individual reads and export the filtered rows to CSV. Values expire after 30 seconds.

### Change an F1355 setting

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
