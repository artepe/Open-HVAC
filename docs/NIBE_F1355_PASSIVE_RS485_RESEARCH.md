# NIBE F1355-28: hardware-observed passive RS485 research

Field observation: 2026-12-08. Scope: one F1355-28, firmware 9445. Experimental, receive-only. This is not a commissioned Home Assistant integration or a verified external Modbus RTU client.

## Evidence

- Three-minute host capture: 189 received USB groups, 13,039 bus bytes, 773 XOR-validated frames.
- 100 measurement frames (command 0x68), 11 distinct registers; the nine remaining slots in each frame were empty. Typical measurement frame interval approximately 2 s.
- Product announcement identified F1355-28 and version 9445; channel 0x0020 had accessory responses. Command 0x6E announced address 11 (external RTU address candidate, not independently tested).
- Alarm register 45001 was zero in all 100 samples. This is not a comprehensive absence-of-faults certification.
- One failed checksum and 98 unframed bytes were reported; early USB buffering affected host timestamps. Capture groups are not necessarily individual frames.

## Observed register subset

Register IDs are NIBE identifiers, not verified zero-based external Modbus addresses. Values below are the final measurement snapshot. Temperature scales are divided by 10.

| ID | Meaning | Final value | Observed range |
|---:|---|---:|---|
| 40004 | BT1 outdoor | 3.3 °C | 3.0–3.4 |
| 40015 | EP14 BT10 brine in | 1.4 °C | 1.4–2.6 |
| 40016 | EP14 BT11 brine out | -5.3 °C | -6.7 to -5.1 |
| 40071 | BT25 external supply | 32.2 °C | 32.2–40.9 |
| 40152 | BT71 external return | 26.7 °C | 26.7–30.3 |
| 43005 | Degree minutes | -538.9 | -538.9 to -520.1 |
| 43009 | Calculated supply target S1 | 35.8 °C | 35.8 |
| 43091 | Active internal electric addition steps | 1 | 1–2 |
| 43136 | Actual compressor frequency | 31.9 Hz | 29.9–40.1 |
| 44453 | EB101 BT6 hot water load register | 0.0 °C | 0.0 |
| 45001 | Highest-priority active alarm code | 0 | 0 |

Register 44453 has not been associated with a verified physical sensor; zero is not a verified domestic hot water temperature. Register 43136 does not establish an individual compressor identity. Degree minutes and supply target are controller-calculated values read from the bus. Final same-frame external-water delta: 5.5 K; EP14 brine delta: 6.7 K. No flow and matching total electrical/thermal power measurements were available, so no COP was determined.

## Interface and protocol boundary

The F1355 AA101-X10:8/9 accessory bus was observed with a USB-connected Waveshare ESP32-S3 receiver (9600 baud, 8N1 bus; 115200 baud USB console). Firmware reported transmit disabled. A previous attachment caused a communication alarm; do not reproduce the connection on a live installation without verifying the existing accessory, electrical receive-only operation during reset/power loss, termination, polarity, and system restoration. Do not enable a second MODBUS 40 emulator or send active traffic on an occupied bus.

Observed NIBE frame format: `5C ADDR_H ADDR_L CMD LEN DATA XOR`; checksum XOR from address through payload, with 0x5C represented by 0xC5 in checksum. Escaped 5C 5C payload pairs are collapsed after validation. Accessory frame: `C0 CMD LEN DATA XOR`, checksum includes C0. Single-byte 06/15 are ACK/NAK candidates; direction is not established by the capture. Command 68 carries little-endian 16-bit register IDs and value words, FFFF marks unused slots. 69 and 6B are read/write tokens, not evidence of register writes. 6D identifies model/version and 6E announces an RTU address. No 6A individual read response or external standard Modbus RTU traffic was observed.

A real MODBUS 40 accessory may expose an external RTU interface at AA9-X2; identify the installed module and existing master before commissioning a separate client. AA101-X10 is not that external RTU interface. Direct Ethernet scanning found port 23 accepting TCP and immediately resetting with no application data; no usable Ethernet measurement interface was proven.

## Sources and next steps

- NIBE F1355 register export (database 8238): https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf
- Existing F-series protocol library: https://github.com/yozik04/nibe
- Existing gateway implementation: https://github.com/elupus/esphome-nibe

The field study compared the observed subset against manufacturer and upstream register metadata. The complete manufacturer export is not reproduced here pending redistribution/licensing review. Only the 11 observed IDs have this field evidence; other documented IDs are not validated on this device. Next: review the standalone decoder, firmware and register-map provenance; add replay/CI tests, verify safe receive-only hardware, and validate a separate external RTU client if appropriate. No raw customer logs, MAC addresses, serial numbers or firmware backups are included.
