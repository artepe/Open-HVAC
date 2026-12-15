# Contributing

Thanks for helping. The most useful contributions are reports from controllers, firmware versions and connections that have not been tested yet.

## Reporting a controller

Open an issue with the **Controller report** template and include:

- model, application or firmware version (from the panel or the identity read)
- connection type (USB, Modbus RTU, Modbus TCP, MODBUS-200 gateway, native serial)
- which reads and writes you tried, and what the controller answered.

Remove serial numbers, site names, addresses, IP addresses and passwords before posting. Do not attach full controller backups or vendor files.

## Code changes

1. Fork the repository and create a branch from `main`.
2. Keep each pull request to one controller or one topic.
3. Add or update tests in `tests/`. Tests must run without hardware: use the fake ports and fixtures already in the test suite.
4. Run the checks:

   ```sh
   python -m pip install -r requirements-dev.txt
   python -m pytest
   ```

5. Describe what was tested on real hardware, with model and firmware, in the pull request.

## Rules for write paths

Every new write must:

- check the value against documented limits before sending anything
- read the current value first and stop if it differs from what the caller expects
- send one write and read the value back
- never retry automatically
- refuse file, format, boot, key and firmware commands.

## Style

- Python 3.9 compatible, standard library plus `pyserial` where possible.
- Documentation in plain English; user-facing strings in the Service Pro tools are in Finnish.
