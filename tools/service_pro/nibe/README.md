# NIBE F1345 · EMMY COM USB

A Service Pro view for the USB service console of a NIBE F1345 display unit. The console appears on a Mac as `NIBE EMMY COM`, USB `03eb:6119`, at `/dev/cu.usbmodem…`. The view reads the overview, both compressor modules, all settings in the register table and full snapshots. It can compare snapshots, find registers outside the published table and write a setting with readback and a write log.

The session rules below were measured on one F1345-30 with display software 8670R2 (`RV` 8670, 31, 36) on macOS 27, 2026-12-15, using the research client from which the session process is derived. The view has synthetic tests; its first run on the pump is pending. Other models are refused, and other software versions are untested.

## Session rules

These rules come from the macOS kernel USB log of the tested unit. The session process `emmy_session.py` applies them.

| Finding | Rule |
| --- | --- |
| Closing the port sends CDC SEND_BREAK. The firmware stalls it, later control requests time out and the device drops off the bus. | The port is opened once and never closed while the device is present. The session process is detached from the app, so quitting Service Pro leaves it running. End the session by unplugging the cable. |
| A speed change sends SET_LINE_CODING, which the firmware answers after the 2 s macOS timeout. | The open keeps the speed and only switches the tty to raw mode. |
| Opens within about 80 s of enumeration failed; opens after 6 min worked. | The view waits until the device has been on the bus for 6 min. The age comes from the IORegistry `sessionID`. |
| A 65-byte reply stayed in the device until the next command. | One request line carries at most five registers, which keeps register replies below 64 bytes. A timeout stops reads until **Tahdista konsoli** (RV) succeeds. |
| A USB reset while the console is armed leaves it deaf until the pump restarts. | RTS is raised only for a request and lowered afterwards (RTS low, then CRLF). |

Commands sent: `b`, `RV`, `QR`, `AI`, `RI`, `RL` and `WI`. `WI` goes only to a register that the table marks writable, within its raw minimum and maximum, after the current value is read and checked against the value shown when the write was confirmed. Each write is read back, logged with the EEPROM store counter (40969) and limited to one per 2 s and 200 per session. Writes need **Salli kirjoitus**, which lasts 10 minutes. `RM`, `WM` and registers outside 30000–49999 are never requested.

## Register table

The register definitions come from the python package [nibe](https://github.com/yozik04/nibe) (LGPL-3.0, `nibe/data/f1345.json`). They are not part of this repository. Minimum, maximum and default values in that table are raw register values. The converter keeps 521 of the 545 writable entries; the rest have no range and stay read-only. Titles from related NIBE tables are kept as unverified name candidates for registers that the F1345 table leaves out.

```sh
python3 -m pip download --no-deps nibe==2.25.0 -d .
python3 nibe_map.py nibe-2.25.0-py3-none-any.whl nibe_f1345.json
```

## Add to Service Pro Studio on macOS

The add-on expects a local Studio build with the EH-800 view and its embedded Python runtime. It creates a new, ad-hoc signed app with its own Application Support directory and leaves the original bundle intact. In the copy, the older `NIBE F1355-28 · EMMY USB` connection is disabled because it opens and closes the port for every read. Append `--swift /path/to/tools/service_pro/macos` when building with matching Studio Swift sources to open the Service Pro window first.

```sh
python3 build_app.py "$HOME/Desktop/OpenHVAC Service Pro Studio.app" "$HOME/Desktop/OpenHVAC Service Pro NIBE.app" nibe-2.25.0-py3-none-any.whl
```

Open **NIBE · USB**. Plug in the display's USB cable, wait for the countdown and select **Avaa istunto**. The session log and the write log are in `~/Library/Application Support/OpenHVAC Service Pro NIBE/NIBE`.

## Findings on the tested unit

- Compressor EP15 started when the degree minutes reached −60 (47206). EP14 started at −120, which is 47206 minus 47540 (Heat DM diff). Register 49229 reads −200 and is named "DM start value EP14" in the F1355 table, but it was not the start value in heating.
- 7,327 register ids answer in 30000–49999, 5,750 of them outside the published table. 48257 and 48258 answer `TYPE-ERR` to `RL`.
- 40969, 40965 and 40967 count EEPROM stores, failures in total and failures since start. One `WI` to 47206 added one store.
- The display clock was 58 min behind the Mac. 43071 is the display uptime in seconds.

## Tests

`python3 -m unittest discover -s tests -p test_nibe_emmy.py` from the repository root runs the session process and the backend against a fake console on a pty. The fake console replies only while RTS is high and checks line length, batch size and verbs.
