# Ouman EH-203 virtual display

Read the controller from a browser on the same computer. The panel reconstructs
five display pages from serial readings. The arrow keys only change the page in
your browser. A limited set of setpoints can be changed (see
[Changing settings](#changing-settings)). The panel cannot send key presses to
the controller, change the clock or acknowledge alarms.

**First time installing Open-HVAC?** [Download the ready-made panel ZIP](https://github.com/artepe/Open-HVAC/releases/download/eh203-panel-v0.2.0/open-hvac-eh203-panel-0.2.0.zip) and follow the [beginner guide for Windows, macOS and Linux](https://github.com/artepe/Open-HVAC/blob/main/docs/GETTING_STARTED.md#3-try-the-eh-203-browser-display-without-hardware). Use its AI prompt if you need help with installation.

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

## Changing settings

The demo always accepts changes. They go to an in-memory simulator that uses the
same frames, checks and readback as a real controller, and are forgotten when
the server stops. On the virtual display, go to the L1, L2 or hot water page,
press **OK**, adjust with **▲ ▼**, then press **OK** twice to save (**⌂**
cancels). The keyboard works too: arrow keys, Enter and Escape. You can also
select **Edit** on the Settings page, enter a value, select **Review**, then
**Write to simulator**.

In the current source, guarded setting changes on a real controller are enabled by default. Use `--read-only` for monitoring only. No setting is changed until you select and confirm a specific change. The earlier 0.2.0 release requires `--allow-writes` explicitly (the flag also works in current source).

```sh
python -m tools.eh203_panel --port /dev/cu.usbserial-… --open
```

Writable settings: L1/L2 room setpoint, DHW setpoint, L1/L2 night setback,
minimum and maximum supply temperature, parallel curve shift and the five
curve supply points. Each has a fixed range and step. Every write:

1. Requires the controller the panel last read, on firmware 2.x.
2. Reads the block twice. Both reads must match, and the field must still hold
   the value shown in the browser. Otherwise nothing is sent.
3. Changes only that field's bytes and sends the whole 31-byte block once
   (command 82). A write is never retried.
4. Reads the block back twice and reports **Verified**, **Not applied**,
   **Readback differs** or **Unknown**. A lost acknowledgement is settled by
   the readback.

Each change is listed under **Changes** with **Undo**. Undo makes the same checks
and puts back the exact bytes the controller held before the change, also when
that value is outside the ranges above. Live writes are also logged to
`~/.openhvac/eh203-writes.jsonl` (change with `--journal`), including the
block before and after. If the log cannot be written, nothing is sent.

Every writable setting was written, read back twice, undone and read back again
on a real EH-203 with firmware 2.16, through the panel's own code and its web
interface. The L1 room setpoint was also written on 2.18. A readback shows that
the controller stored the value. It does not prove that control behaviour
changed. The 2.16 unit went silent once for about 10 seconds after a write, so
reads (never writes) are repeated for up to about 15 seconds. Try one change at
a time, compare it with the controller's own display, and keep the controller
powered and connected until the readback finishes.

### Settings stored in two places

The tested 2.16 unit keeps a second copy of the parallel shifts and of the
curve points at −20, 0 and +20 °C, and updates it by itself. The panel handles
this in two ways. It reads the block again before each write and changes only
the field you selected, so an old copy from the screen is never sent back.
After a write it reads the settings blocks again. If the panel is paused, select
**Start** to refresh the other copy. The [list of linked bytes](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/eh203/2.16/linked-bytes.csv)
and the [write status by block](https://github.com/artepe/Open-HVAC/blob/main/docs/ouman/eh203/README.md#write-status-by-block)
have the details. Relay schedules cannot be changed from the panel. A bench
write to them was acknowledged but not stored as sent.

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
