# Ouflex console tool

Finds a serial console, records it without transmitting, and reports what the boot log shows.

**Status: tested with pseudo-terminals only.** It has not been run against a controller, and it
is not known whether the Ouflex mini-USB connector carries the console. Read the
[console notes](../../docs/ouman/ouflex/console/README.md) and measure the connector first.

macOS or Linux, Python 3.10 or later, standard library only. USB device listing needs macOS.

```sh
python3 tools/ouflex_console/console.py detect
python3 tools/ouflex_console/console.py listen /dev/cu.usbserial-XXXX
python3 tools/ouflex_console/console.py analyze path/to/console.raw
```

| Command | Transmits | What it does |
|---|---|---|
| `detect` | no | Compares USB devices and serial ports before and after you plug in the cable |
| `listen` | no | Records at 115200 8N1 until Ctrl-C. Reopens a port that disappears and logs the gap |
| `analyze` | no | Lists facts with line numbers, separately from inferences with their basis |
| `inspect` | yes | Sends the fixed commands in `COMMANDS` to a shell you have already logged in to |

`listen` opens the port with `O_RDONLY`, so a write fails in the operating system. The adapter
hardware can still disturb the line when it is plugged in or opened. Leave the controller's
RX line unconnected during a boot recording: one received byte can stop the U-Boot autoboot.

Each recording gets its own folder under `~/Documents/OpenHVAC-Ouflex-console`:
`console.raw` (exact bytes), `console.jsonl` (timed), `session.json` (SHA-256) and `report.md`.
The report masks MAC addresses, IPv4 addresses and labelled serial numbers. The other files do
not, so do not publish them.

## inspect

Use it only on a controller you own or have permission to examine. It needs `--authorized` and:

1. listens for 10 s and stops without sending if it sees boot output
2. sends one carriage return and stops at a login, password or U-Boot prompt
3. sends the listed commands, one at a time, and stops if the prompt does not return.

It never sends a user name or password. No command writes a file, starts a service or changes a
setting. `inspect.jsonl` holds unmasked output.
