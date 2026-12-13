# OpenHVAC Thermia Service Studio

Experimental local service tools for Genesis. Use the source checkout with
Python 3.12. Run commands from its root. The standalone driver ZIP lacks
the Studio tools. No cloud login or broker is needed for the demo.

## Try the dashboard

```sh
python3 tools/thermia_studio.py demo
```

Open http://127.0.0.1:8765 and stop with Ctrl+C. The demo creates a temporary
synthetic recording with one inverter alarm that subsequently clears.
The history lists event onsets, including connection failures. Check the
latest reading and its timestamp for current status. Demo values stay fixed.

## Record and review

Use one database per device. Replace the example address and unit with
the local BMS settings after checking the Genesis 14 point definitions.
Start the recorder and viewer in separate terminals.

```sh
python3 tools/thermia_studio.py diagnostics record 192.0.2.10 --unit 1 --db ~/mega.sqlite
python3 tools/thermia_studio.py monitor ~/mega.sqlite serve
```

The viewer reads SQLite on loopback every five seconds. It shows the last
120 valid compressor samples and 100 event onsets. Gaps between samples can
span outages. The recorder rotates slower points, so timestamps can differ.
The web interface cannot send device commands. Keep recordings, reports,
credentials and audit logs outside the source checkout.

Use the event number displayed in the dashboard to export its context.

```sh
python3 tools/thermia_studio.py diagnostics report ~/mega.sqlite ~/event.html --event 1
python3 tools/thermia_studio.py diagnostics catalog 17.1 --search inverter
python3 tools/thermia_studio.py diagnostics catalog 14 --search 4/69
```

## Compatibility

| Component | Scope |
| --- | --- |
| Offline map browser | 10 (412 rows), 12 (445), 14 (455), 17.1 (484) |
| Recorder | Selected Genesis 14 points. Browsing a map leaves polling unchanged |
| [Meter](thermia-mega-energy.md) | 14.00 with Current limiter, experimental |
| [MQTT driver](../modules/thermia-genesis/README.md) | Separate genesis-9-candidate and mega-v14 profiles |
| [Heating curve](thermia-genesis-write.md) | Experimental Genesis 12 single point CLI, dry run by default |

Reference maps use zero-based addresses. The [index](../tools/thermia_register_index.json)
lists source documents. Short display names for [14](https://www.thermia.fi/media/mgxiv3f0/modbus_mega_genesis_14_x029058en.pdf)
and [17.1](https://www.geotherma.be/wp-content/uploads/2026/02/Modbus-protocol-for-Genesis-platform-17.1-MEGA.pdf)
come from local document extracts matched by function and address.
Seven long descriptions fall back to numeric identifiers. Conflicting
Genesis 14 coil entries 62 and 63 remain excluded. Names confer no write
permission or validation of a device. Confirm the model and firmware locally.

## Other commands

```sh
python3 tools/thermia_studio.py monitor ~/mega.sqlite mqtt --device lab
python3 tools/thermia_studio.py mqtt --help
python3 tools/thermia_studio.py meter --help
python3 tools/thermia_studio.py simulator --help
python3 tools/thermia_studio.py curve --help
```

The monitor MQTT export prints discovery and state JSON lines from a snapshot.
Check timestamps before forwarding. For live publishing install
`python3 -m pip install -r modules/thermia-genesis/requirements.txt` in a
virtual environment. Select the host, broker, unit and profile explicitly.
Use THERMIA_MQTT_USERNAME and THERMIA_MQTT_PASSWORD for credentials.
The live publisher polls separately. Avoid concurrent polling on limited
controllers. The curve command retains its own confirmation, audit and
firmware checks. Physical writes remain unverified.

See [diagnostics](thermia-genesis-diagnostics.md) for recording and analysis details.
