# OpenHVAC — Modbus edition

Local monitoring and selected documented setpoint operations for Ouman controllers using Modbus RTU and TCP. Independent project, not affiliated with Ouman Oy.

This distribution is a limited source snapshot for review, not a certified production release. It contains no native service-port drivers, proprietary protocol research, firmware analysis or commercial desktop application.

## Scope

| Model | Interface | Validation |
| --- | --- | --- |
| C203 application 1.5.4 | Modbus RTU, read only | One controller: 763 of 764 mapped points read via ESP32 bridge; direct adapter tested offline |
| EH-201/V, EH-201/L, EH-203 | Documented MODBUS-200 interface | Selected setting definitions and offline tests; physical write validation pending |
| A203, S203, C203 (other mapped versions) | Documented Modbus profiles | Version-specific definitions and offline tests; physical validation pending |

The C203 1.5.4 tool does not write settings. The separate register library exposes only selected documented setting operations; these are not verified on physical hardware. Never assume a register's encoding limits are safe operating limits.

## Files

* [C203 RTU reader and setup](tools/service_pro/c203/README.md)
* [Version-specific register metadata](ouman_203.py)
* [Modbus TCP client](modbus_tcp.py)
* [Offline tests](tests/)

The C203 reader uses manufacturer-published XML files locally; the files themselves are not bundled. The directory name is retained for compatibility with existing imports. No Service Pro desktop build is included.

## Local checks

```sh
python3 -m venv .venv
.venv/bin/python -m pip install pyserial==3.5
.venv/bin/python -m unittest discover -s tests
```

## Safety and compatibility

Use only equipment you are authorized to service. Start with reading, compare values against the controller panel, and verify exact model, application version, address base and scaling. For any documented setting change, preserve the original value and verify the result. There is no automatic rollback. Keep credentials, site exports and operational logs outside the repository. Do not expose Modbus directly to the internet.

See the [MIT license](LICENSE). Previously published versions retain their existing license terms.
