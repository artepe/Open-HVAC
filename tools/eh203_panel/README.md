# Ouman EH-203 virtual display

Read the controller from a browser on the same computer. The panel reconstructs
five display pages from serial readings. The arrow keys only change the page in
your browser. The panel cannot change settings, send key presses to the
controller or acknowledge alarms.

## Try it without hardware

Use Python 3.10 or later. Run these commands from the repository root or the
extracted package directory.

```sh
python -m pip install pyserial==3.5
python -m tools.eh203_panel --demo --open
```

The demo uses synthetic data and never opens a serial port. If no browser
opens, visit [the local panel](http://127.0.0.1:8723/). Press Ctrl+C in the
terminal to stop the server before switching to a controller.

## Connect a controller

Use a native RS-232 connection at 4800 baud, 8N1 with no flow control. See
[Ouman's PC connection diagram, page 42](https://ouman.fi/documentbank/EH-203__manual__en.pdf#page=42).
Use one reader per port. Close any other software polling the controller.

```sh
python -m serial.tools.list_ports
python -m tools.eh203_panel --port /dev/ttyUSB0 --paused --open
```

Replace the example port with your device path, such as a macOS
`/dev/cu.usbserial-…` port. Select **Start** when ready. The first cycle takes
about 20 seconds. Without `--paused`, polling starts immediately.

- **Overview** shows outdoor temperature, heating circuits L1 and L2,
  domestic hot water (DHW), heating curves and the clock offset. Use the
  left and right arrows to change pages. Escape returns to the first page.
- **Readings** lists 11 inputs, relay states and available valve commands.
  Choose a signal to plot. Export the last 1,440 complete samples as CSV.
  Closing the server clears the in-memory history.
- **Settings** searches up to 88 fields. The table includes the native block
  ID and zero-based payload offset for each entry.
- **Schedules** shows weekly entries using the controller's clock. A scheduled
  event alone does not establish a change in heating.
- **Connection** shows the last read attempt, successful cycles and sampled
  blocks. A detected USB adapter alone does not establish communication.

Select **Pause** to stop polling or **Read now** to request a full refresh.
Use `--http 8724` to change the loopback port and `--idle 150` to exit after
150 seconds without browser polling. The web server binds to 127.0.0.1 only.

## Data quality and limits

The panel checks the EH-203 identity at both ends of a cycle, validates
frame lengths, address echoes and checksums, and waits at least 0.5 seconds
between requests. A failed cycle keeps the last complete readings marked
stale. Measurements refresh about every 20 seconds and settings about every
two minutes. The controller clock and computer clock are sampled together
during the cycle. No time correction is sent.

The native reader was previously exercised on one EH-203 running firmware
2.18. Panel tests use simulated serial responses and offline replay. The
controller with the missing display did not reply during testing. The cause
is unknown. A controller that cannot answer serial requests cannot provide
live readings. Firmware 1.x uses a smaller, unverified set of blocks.

Treat the setting map, automatic mode interpretation and optional sensor
assignments as experimental. A blank reading may indicate an unused input,
an ambiguous zero or a fault code. Valve commands do not measure physical
travel. Keep independent alarm monitoring in service.

For offline analysis add `--recording file.jsonl` to the **paused** port
command. This accepts the existing full 71-block EH-203 2.18 capture format.
Multiple recordings must identify the same device. The Recording view is
separate from live polling. Switching views does not stop an active reader.
Keep captures private as they contain unique identifiers.

## Sources

The read-only driver and offline decoder build on the
[Open-HVAC EH-203 work](https://github.com/artepe/Open-HVAC/pull/83).
The field map includes definitions from the
[EH-203 Manager registry](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/src/ouman_eh203/registry.py)
under the MIT license. The notice is in `docs/ouman/eh203/NOTICE.txt`.
The L2 room setting and measurement addresses use the Ouman Trend mapping.
No vendor files are included.
