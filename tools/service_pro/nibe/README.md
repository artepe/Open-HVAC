# NIBE F1345 · EMMY COM USB

A Service Pro view for the USB service console of a NIBE F1345 display unit. The console appears on a Mac as `NIBE EMMY COM`, USB `03eb:6119`, at `/dev/cu.usbmodem…`. The view reads the overview, both compressor modules, all settings in the register table and full snapshots. It can compare snapshots, find registers outside the published table and write a setting with readback and a write log.

The session rules below were measured on one F1345-30 with display software 8670R2 (`RV` 8670, 31, 36) on macOS 27, 2026-12-15 and 2026-12-16. The session process and the backend ran on that pump on 2026-12-16; see [First run on the pump](#first-run-on-the-pump). Other models are refused, and other software versions are untested.

## Session rules

These rules come from the macOS kernel USB log of the tested unit. The session process `emmy_session.py` applies them.

| Finding | Rule |
| --- | --- |
| Closing the port sends CDC SEND_BREAK. The firmware stalls it, later control requests time out and the device drops off the bus. | The port is opened once and never closed while the device is present. The session process is detached from the app, so quitting Service Pro leaves it running. End the session by unplugging the cable. |
| The first open after each enumeration sends SET_LINE_CODING, also when the speed is kept. The firmware normally completes it within milliseconds (open 9.7 ms). Once, 6 min after the cable had been pulled while a session held the port open, it did not: the open took 2.2 s (the macOS timeout) and the device left the bus 15 s later. | The open keeps the speed and only switches the tty to raw mode, so no further SET_LINE_CODING is sent. An open slower than 1 s stops the session before anything else is sent: no termios change, no RTS, no CRLF. The port stays open until the device leaves the bus. |
| Every failed open followed a stalled control request or that cable replug. Age alone did not decide it: 361 s failed, 362 s and 605 s worked. | As a precaution the view still waits until the device has been on the bus for 6 min. The age comes from the IORegistry `sessionID`. |
| A 65-byte reply stayed in the device until the next command. | One request line carries at most five registers, which keeps register replies below 64 bytes. A timeout stops reads until **Resync console** (RV) succeeds. |
| A USB reset while the console is armed leaves it deaf until the pump restarts. | RTS is raised only for a request and lowered afterwards (RTS low, then CRLF). |

Commands sent: `b`, `RV`, `QR`, `AI`, `RI`, `RL` and `WI`. `WI` goes only to a register that the table marks writable, within its raw minimum and maximum, after the current value is read and checked against the value shown when the write was confirmed. Each write is read back, logged with the EEPROM store counter (40969) and limited to one per 2 s and 200 per session. The log entry is made before `WI` is sent. If the connection is lost before the readback, the entry stays as **not confirmed**: resync the console, read the setting and use **Undo** if it changed. Writes need **Allow writes for 10 min**. `RM`, `WM` and registers outside 30000–49999 are never requested.

## Register table

The register definitions come from the python package [nibe](https://github.com/yozik04/nibe) (LGPL-3.0, `nibe/data/f1345.json`). They are not part of this repository. Minimum, maximum and default values in that table are raw register values. The converter keeps 521 of the 545 writable entries; the rest have no range and stay read-only. Titles from related NIBE tables are kept as unverified name candidates for registers that the F1345 table leaves out.

```sh
python3 -m pip download --no-deps nibe==2.25.0 -d .
python3 nibe_map.py nibe-2.25.0-py3-none-any.whl nibe_f1345.json
```

## Add to Service Pro Studio on macOS

The add-on expects a local Studio build (0.8 or later) with the EH-800 view and its embedded Python runtime. It creates a new, ad-hoc signed app with its own Application Support directory and leaves the original bundle intact. In the copy, the older `NIBE F1355-28 · EMMY USB` connection is disabled because it opens and closes the port for every read. Append `--swift /path/to/tools/service_pro/macos` when building with matching Studio Swift sources to open the Service Pro window first.

```sh
python3 build_app.py "$HOME/Desktop/OpenHVAC Service Pro Studio.app" "$HOME/Desktop/OpenHVAC Service Pro NIBE.app" nibe-2.25.0-py3-none-any.whl
```

Open **NIBE · USB**. Plug in the display's USB cable, wait for the countdown and select **Open session**. The session log and the write log are in `~/Library/Application Support/OpenHVAC Service Pro NIBE/NIBE`.

## First run on the pump

2026-12-16, session process 20261216.1 started with the app's Python and talking to the backend over the app's socket, display uptime 19 min at open:

- Open 9.7 ms, identity and clock, then idle disarmed.
- Overview and both compressor modules; EP15 went from stopped to running during the run.
- Map snapshots of 1,577 registers in 20.6 s. The diff of the snapshots before and after the write test showed only live values and 40969 +2.
- Discovery: 7,327 ids, the same set as the research scan of 2026-12-15. Wide snapshot of 7,327 registers in 111 s, with a monitor polling in parallel.
- Write 47206 −60 → −61 with permission, expected value and readback, then **Undo** back to −60. A write without permission was refused. 40969 rose by one per write; 40965 and 40967 stayed 0.
- One step up and back on nine settings of functions that are not in use, one of each size and factor (u8, s8, s16 and u16, factors 1 and 10), for example 47415 pool pump speed 70 → 71 and 47049 hot water Economy stop 48.0 → 48.1 while the mode is Normal. Each read back the new value at once and after 3 s, and undo restored and read back the original. 40969 rose by one per `WI`, and the snapshot diff showed no changed setting apart from the live degree minutes.
- Thirteen writes that had to be refused were refused before any `WI`: no permission, a read-only register, a register outside the table, out of range, wrong precision, a missing value and a changed current value, the same cases sent straight to the session process, and a second write within 2 s.
- By the end of the write tests the session had sent 9,504 command lines and 24 writes, with no timeout, no malformed reply and no USB error in the kernel log.

## Findings on the tested unit

- Compressor EP15 started when the degree minutes reached −60 (47206) and stopped in the minute they rose above 0. EP14 started at −120, which is 47206 minus 47540 (Heat DM diff). Register 49229 reads −200 and is named "DM start value EP14" in the F1355 table, but it was not the start value in heating.
- 7,327 register ids answer in 30000–49999, 5,750 of them outside the published table. 48257 and 48258 answer `TYPE-ERR` to `RL`.
- 40969, 40965 and 40967 count EEPROM stores, failures in total and failures since start. One `WI` to 47206 added one store.
- The display clock was 58 min behind the Mac. 43071 is the display uptime in seconds. It dated two display boots, 2026-12-15 16:11:44 and 2026-12-16 10:33:26, each to the same second as a USB enumeration.
- 40969 does not survive a display boot. It read 144427 after both boots, although after the first one it had reached 144430 (two writes and a compressor start). Compare it within one boot only.
- A compressor start adds one EEPROM store (40969 +1, EP15 start 2026-12-16 10:54).
- A setting write takes effect in control, but the calculated supply temperature follows slowly. With Heat Offset S1 (47011) raised from 1 to 2 for 3 min, Calc. Supply S1 (43009) rose from 32.8 to 33.9 °C by about 0.1 °C every 10–20 s while the outdoor average stayed at 1.6 °C, and it returned to 32.8 °C after undo.
- 40588 counts the seconds since the EP15 start and returned to 0 at the stop. 43400 counted alongside it and kept the run length, 2,020 s, after the stop. One start and one stop were observed.
- Registers that only the F1355 table names also answer, for example 49243–49252 (EP15 pump speeds). They hold the same values as the F1345 settings 47413–47418 (70 % heating, 100 % brine), so the readings do not show which of them EP15 uses.

## Tests

`python3 -m unittest discover -s tests -p test_nibe_emmy.py` from the repository root runs the session process and the backend against a fake console on a pty. The fake console replies only while RTS is high and checks line length, batch size and verbs. The session and backend tests need macOS and are skipped on other systems, where only the map test runs.
