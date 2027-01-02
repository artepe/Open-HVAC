# Local measurement history

Record one controller to a local SQLite database on a Raspberry Pi, Linux PC or Mac.
The logger reuses the project's readers and never sends setting changes. It runs
independently of Home Assistant. No server, account or network connection is
required for recording or viewing a report.

Use a source checkout of Open-HVAC and run these commands from its root.
This tool is separate from the Home Assistant and Marketplace packages.

## Try a day of simulated data

Python 3.10 or later with SQLite is sufficient. Choose a private directory outside
the checkout. The report and CSV commands always create new files.

```sh
mkdir -p -m 700 "$HOME/hvac-history"
D="$HOME/hvac-history"
python3 -m tools.logger demo --db "$D/demo.sqlite"
python3 -m tools.logger report --db "$D/demo.sqlite" --out "$D/demo.html"
python3 -m tools.logger csv --db "$D/demo.sqlite" --out "$D/demo.csv"
```

Open `demo.html` in a browser. Select **L1 supply**. The simulation includes
283 valid readings, one missing sensor value and four failed polls. Move the
slider to inspect the gaps. Select **L1 deviation** to see how closely supply
water followed its target. The demo never opens a serial port.

## Record a controller

Use an explicit local port. Stop any other reader of that port first, including
Home Assistant and the EH-203 panel. If Home Assistant already owns the
connection, its Recorder is normally the better choice. Do not run both readers
on one port. Use a separate database per physical controller and a stable
device path. Only the profile is saved, so swapping two units of the same model
cannot be detected from the database.

| Model argument | Link | Readings and limits |
| --- | --- | --- |
| `eh800` | EH-800 or EH-800B Mini USB | Checks the USB product and controller identity. Reads the 28 measurement positions, including L1 supply, calculated target, outdoor temperature and reported valve position. Unidentified positions keep numbered names. |
| `eh201v` | EH-201/V native RS-232 | Hot water supply and circulation, reported valve position, inputs and relays. |
| `eh203` | EH-203 native RS-232 | Temperatures, targets, available valve commands and status bits. The calculated supply targets are provisional. |
| `203gt` | Lämpöässä 203GT native RS-232 | Experimental 203T version 0.47 only. Includes tank temperatures, hot gas and run hours. No inferred heater or compressor operation. |

Use the [EH-203 connection notes](../../docs/ouman/EH203_RS232.md) or
[EH-800 USB notes](../../docs/EH800B_USB_PROTOCOL.md) to check the interface.
For example, replace the port below with the actual EH-800B port. Compare a
single poll with the device panel before starting continuous recording.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyserial==3.5
D="$HOME/hvac-history"
.venv/bin/python -m tools.logger record --model eh800 --port /dev/ttyACM0 --count 1 --db "$D/heating.sqlite"
.venv/bin/python -m tools.logger csv --db "$D/heating.sqlite" --out "$D/first.csv"
.venv/bin/python -m tools.logger record --model eh800 --port /dev/ttyACM0 --interval 60 --db "$D/heating.sqlite"
```

The default interval is 60 seconds. The minimum is 30. A serial poll can take
several seconds. Overruns skip missed starts. Ctrl+C or SIGTERM requests a
stop after the current cycle. Exit status 1 indicates at least one failed poll.
Status 2 indicates a command or storage error. Without `--count` the logger
continues until stopped. By default all history is retained. The optional
`--keep-days 90` permanently deletes polls older than 90 days on each save.
Check the host clock before turning on retention.

## Review a time range

Use a second terminal or stop recording first. A report contains at most 10,000
polls. For a longer interval, use CSV or choose a smaller window. Both commands
accept ISO timestamps with an explicit UTC offset. The start is included and
the end excluded.

```sh
D="$HOME/hvac-history"
python3 -m tools.logger report --db "$D/heating.sqlite" --since 2027-01-02T00:00:00+02:00 --until 2027-01-03T00:00:00+02:00 --out "$D/day.html"
python3 -m tools.logger csv --db "$D/heating.sqlite" --out "$D/history.csv"
```

Reports show UTC and an arithmetic average of available samples. Missing
values and interrupted polls break the trend. A time gap longer than three
times the median interval also breaks the line when at least three intervals
are available. A report is an offline snapshot. Generate a new one to include
later readings.

The database stores UTC completion times in `polls.at_ms`. Join
`readings.poll_id` to `polls.id` to query names, values, units and quality.
The CSV contains one row per point or one error row for a failed poll.
Digital values are 0 and 1. Sensor faults keep a blank value and a quality
label. A failure never copies the previous sample.

| Derived point | Calculation within a single poll |
| --- | --- |
| `l1_deviation`, `l2_deviation` | Supply minus calculated supply target, in K. Positive means warmer than requested. |
| `dhw_delta` | Hot water supply minus circulation return, in K. |
| `tank_delta` | Tank top minus tank bottom, in K. |

Differences require two temperature channels. A missing input produces no
numeric result. Valve commands and deviations alone cannot establish that
a valve is stuck. Check the actual installation before diagnosing a fault.

## Interruptions and privacy

A failed controller poll records `connection_failed` or `invalid_response`.
The next scheduled poll opens a fresh session. During a temporary SQLite
write failure the running process queues up to 120 polls in memory. It then
marks `storage_paused` and suspends reads until the transaction succeeds.
Pending data can be lost on power failure or process termination. Check stderr
for unsaved cycles. Keep the database on a local disk and back it up with
SQLite's backup facility or after stopping the logger.

Keep the database, its journal files and exports private. Reports embed the
selected readings. No serial numbers, port paths or raw frames are stored.
The automated tests use saved replies and simulated devices. Confirm signal
names on your own controller before relying on them.
