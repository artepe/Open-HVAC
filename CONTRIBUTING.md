# Contributing

Thanks for helping. The most useful contributions are reports from controllers, firmware versions and connections that have not been tested yet.

## Reporting a controller

Open an issue with the **Controller report** template and include:

- model, application or firmware version (from the panel or the identity read)
- connection type (USB, Modbus RTU, Modbus TCP, MODBUS-200 gateway, native serial)
- which reads and writes you tried, and what the controller answered.

Remove serial numbers, site names, addresses, IP addresses and passwords before posting. Do not attach full controller backups or vendor files.

## Identifying a local build

When reporting a problem with a ZIP, include the component, version, commit and
`tracked_dirty` from `BUILD.json` if present. A build from the current source
can have the same filename as an older release. A true `tracked_dirty` means
the checkout had staged or unstaged changes to tracked files. A null value
means the revision could not be determined. Compare the `sha256` entries to
identify which packaged files differ. These checksums do not authenticate a release.

## License of contributions

By submitting a pull request you license your work under the project's
[MIT License](LICENSE). You keep your copyright. List any third-party material
with its source, license and notices in the pull request.

## Code changes

1. Fork the repository and create a branch from `main`.
2. Keep each pull request to one controller or one topic.
3. Add or update tests in `tests/`. Tests must run without hardware: use the fake ports and fixtures already in the test suite.
4. Run the checks:

   ```sh
   python -m pip install -r requirements-dev.txt
   python -m ruff check .
   python -m pytest
   ```

   The syntax of the browser pages is checked when [Node.js](https://nodejs.org/) is installed. After changing Studio, also run `tools/service_pro/test_studio.sh` on a Mac.

5. Describe what was tested on real hardware, with model and firmware, in the pull request.

### Check the Home Assistant packages

For changes to drivers, setup or packaging, run the same integration check as CI.
Use a separate Python 3.14 environment for the pinned Home Assistant version.

```sh
python3.14 -m venv dist/ha-env
dist/ha-env/bin/python -m pip install -r requirements-dev.txt homeassistant==2026.12.2 home-assistant-frontend==20261125.5
dist/ha-env/bin/python tools/release/build_releases.py --out dist/ha-check home-assistant ouflex eh800b
dist/ha-env/bin/python tools/release/check_ha.py dist/ha-check/*.zip
```

The check boots temporary Home Assistant instances and uses simulated controllers.
It does not require the configuration directory from a running installation.
The normal pytest run also checks guide links, tracked JSON files, private
identifiers and package contents without contacting GitHub.

See [local validation](docs/VALIDATION.md) for the two synthetic field visits,
the extracted package checks and the mobile and desktop browser tests.

## Rules for write paths

Every new write must:

- check the value against documented limits before sending anything
- read the current value first and stop if it differs from what the caller expects
- send one write and read the value back
- never retry automatically
- refuse file, format, boot, key and firmware commands.

The [Ouflex application loader](docs/ouman/ouflex/loader/README.md) is an exception, because it replaces a whole application instead of changing a value. It is for test controllers only, and it must:

- write only the application package, always to the same path
- send nothing before the user has confirmed that run
- save a complete backup of the controller's application before sending
- send once, without automatic retries
- report success only when the controller itself says that the new application has started, and does not report trouble with its I/O board
- run only when a person starts it, never from Home Assistant or a schedule.

Any other tool that needs such a command needs its own exception here first.

## Style

- Python 3.10 compatible, standard library plus `pyserial` where possible.
- Everything in English: code, messages, user interfaces and documentation.
