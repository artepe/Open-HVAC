# EH-203 2.16 transport and firmware-interface follow-up

[EH-203 research index](../README.md) · [2.16 bench report](README.md) · [Native protocol](../../EH203_RS232.md)

On 21 December 2026, further experiments used one EH-203 2.16, build `Sep 16 10`, connected through an FT232R at 4800 bit/s, 8N1. The native application reads used command `81` hex. No settings were written during these experiments. Raw captures remain private because the identification payload contains a device-specific identifier.

## Address and argument handling

A complete sweep of the high address byte, with low byte `01`, returned 257 bit-identical valid replies (256 values and the repeated baseline). Each reply carried address `0001`, status `06` hex and 31 payload bytes. Additional targeted probes included `0100`, which returned an error, and `0112`, which returned ID `0012` with its two-byte payload.

A separate follow-up compared high bytes `01`, `02`, `10`, `7F`, `80` and `FF` against the zero-high-byte baseline for each of low-byte IDs 0, 17, 18, 45, 98, 99, 101 and 255 (decimal). All 48 comparisons matched both the response address and payload and the error-bit classification. There were 58 valid replies including eight baselines and two identity checks. Status bits other than the error bit were not required to match. See [address comparison data](transport-address-comparisons.csv). This establishes address aliasing for the tested operation and IDs. It does not establish a general 16-bit memory read or the behavior of different commands.

Thirteen additional read requests for IDs 1 and 18 contained extra argument bytes, including `00`, `01`, `FF`, `0001`, `0104`, `0012` and `00000010` hex. The replies retained the normal full block. Seventeen larger requests carried 8–182 additional bytes; all returned ID 1 unchanged. The longest complete request was 188 bytes (LEN 184). Correct SUM8 included the extra data even though the read did not use it to select different bytes. Incorrect SUM8, including a checksum calculated without the extra bytes, elicited `02 01 02 00 FF 02`. An oversized LEN without the declared bytes produced silence. This demonstrates request acceptance at the observed size, without identifying RAM capacity or internal buffering strategy.

## Framing and transaction timing

A valid request split after three bytes was tested with five repetitions for each nominal delay from 0 to 50 ms in 5 ms increments. All 35 tests at 0–30 ms succeeded, three of five at 35 ms succeeded, and none at 40–50 ms succeeded. Failures were silent. All subsequent control reads succeeded. Delays refer to host writes through USB, so the exact physical inter-byte timeout remains unknown.

Two complete read requests (ID 18, then ID 1) were sent before reading replies. Both replies were valid in 0/9 trials at nominal intervals 0–10 ms, 3/3 at 20 ms, 2/3 at 30 ms, and 21/21 at 40–200 ms. Closely spaced requests could yield errors, a single reply or invalid bytes. Appending or prepending `00`, `FF`, or a second STX in the same write caused rejection or silence in the relevant tests; an STX or an embedded read frame inside declared payload bytes was accepted. In 66 boundary trials using an extra `00`, all six tests per interval at 35, 40, 50 and 80 ms recovered the ordinary reply; at 0–15 ms none did. This supports a receive-state boundary on the order of tens of milliseconds. Continue to issue one request at a time and retain the existing conservative 500 ms transaction gap.

## Status sequence after startup

After restart the first eight replies repeatedly showed `(status & 0x38) >> 3` advancing from 1 through 7 and then 0. The sequence persisted with 1 s, 2 s and irregular 0.18–4 s intervals between queries. Other status bits varied independently, including an event during the irregular series. The result supports a request-associated startup counter or state sequence; its exact meaning and interaction with the pending-message predicate are unresolved. Do not interpret every change in these bits as an alarm. Existing status validation and omission of ID 46 in routine monitoring remain appropriate.

## Timing at the USB endpoint

The FT232R receive endpoint was inspected directly, including its two status bytes. A known ID 1 query first verified a valid 37-byte reply and no line error. All 92 subsequent requests returned valid frames (including the expected error frame for ID 0). Times were measured from the host write to the first USB packet containing data and to the final packet forming the reply. The first identification request after restart took about 241 ms to first data. The following table includes that startup sample.

| ID | Samples | Payload bytes | First data median (ms) | Complete frame median (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 12 | 0 | 18.03 | 28.36 |
| 1 | 8 | 31 | 41.50 | 115.87 |
| 17 | 12 | 31 | 41.02 | 115.70 |
| 18 | 12 | 2 | 20.12 | 34.50 |
| 95 | 12 | 31 | 40.73 | 115.51 |
| 98 | 12 | 182 | 43.67 | 434.21 |
| 99 | 12 | 182 | 43.66 | 434.35 |
| 101 | 12 | 31 | 41.59 | 115.81 |

The 182-byte blocks took only slightly longer to begin than the 31-byte blocks. Their complete transmission time is consistent with the serial bit rate. These host-side measurements do not identify the CPU clock or scheduling architecture. See [all timing observations](transport-usb-timing.csv), with payloads omitted.

## Startup, programming interface and GSM mode

* Repeated passive startup captures at 4800 bit/s and alternating rates from 1200 to 115200 bit/s found no spontaneous bytes. The rotating-rate captures had gaps in coverage. A 60-second BREAK window included a user-confirmed restart and produced no detected data; a subsequent ordinary read succeeded. No bootloader banner or programming interface was identified.
* With the documented B–D GSM-mode jumper fitted, ordinary native ID 1 reads ceased responding. Passive UART capture and local modem emulation at 4800, 9600, 19200 and 115200 bit/s did not establish the controller's GSM protocol. Some captures included host-generated modem indications. Reanalysis of the 115200 bit/s emulator capture found 84 received bytes in 12 chunks, comprising 64 zero bytes and 20 `E0` hex bytes. The bytes contained no printable ASCII, CR/LF or AT prefix. This is evidence of recorded receive activity, but its source and actual wire encoding remain unknown. No outgoing AT command was verified. The jumper was removed with power isolated and the native interface recovered.
* Experimental FT232R bit-bang capture collected 16,355,753 samples in 100 seconds with RXD high throughout. The nominal 750 kHz rate exceeded the observed USB throughput of about 163 k samples/s; short transitions could have been missed. The generated bit-bang UART waveform did not elicit a valid reply, and its physical timing was unverified. A normal UART query subsequently worked. Another passive USB startup capture at alternating baud rates detected neither data nor framing, parity, overrun or BREAK indications.

## Controller hardware and PC-side analysis

A PCB photo of the related EH-201GT shows a socketed approximately 32-pin PLCC device with a software-version label and test points marked TXD, RXD, ECLK, EOUT, SCLTEST and SDATEST. An EH-203 forum discussion describes swapping an EPROM and incompatibility with EH-201GT program code. Neither establishes the actual EH-203 board layout. The [manufacturer's later 2.18c manual, page 44](https://kauppa.ouman.fi/wp-content/uploads/2026/01/EH-203_ver.2.18c-_FIN_press.pdf#page=44) shows an apparent 100-pin NEC device without a reliably readable part number. Exact processor, instruction set, program memory, RAM, RTOS and firmware image remain unknown.

Static REA/Hopper observations on Windows PC libraries (image virtual addresses, not controller addresses):

| Component | Evidence |
| --- | --- |
| OMSER.DLL | SHA256 `6e911a60e1ffe734aafda032dc0abfe232755bd51406bc45bba89d9e6c8567b6`. `OMS_Open` at 0x4020B8 uses direct 4800 and modem 9600 defaults with INI overrides (ev_0850a528). `OMS_Write` at 0x402354 passes a command and 16-bit address to 0x402880 (ev_2bb81d07). |
| OMSER.DLL control lines | `EscapeCommFunction` calls at 0x401D34 and 0x401D6C use DTR and RTS operations; BREAK operations were absent from the inspected calls (ev_dc5f7f32, ev_d4132e61, ev_e733d0d4). Separate BREAK imports were absent (ev_bae4b504). |
| OMSER.DLL modem parser | 0x401730 splits semicolon-delimited setup commands (ev_fd821862), and 0x401A08 recognizes modem result codes including OK, ERROR, RING, BUSY, NO CARRIER and CONNECT (ev_6993e5c9). |
| OumanGSMIF.dll | SHA256 `069f21ab6aca89f220a5cf80dfa01d406ac54bd718e24ea69cdb53d3a1c2330b`. AT commands for PIN, SMS and modem configuration were found (ev_8e740a32). These establish the PC library's capabilities. Controller-originated AT commands were not observed. |

Relevant source references: [EH-203 manual, modem wiring](https://ouman.fi/documentbank/EH-203__manual__fi.pdf#page=39), [EH-201GT board photo](https://i.imgur.com/vffNmFJ.png), [EPROM discussion](https://www.maalampofoorumi.fi/index.php?topic=7092.40), [Taitaja assembly exercise](https://manualzilla.com/doc/5714104/ouman-eh-203---skills-finland-ry), [FTDI bit-bang application note](https://ftdichip.com/wp-content/uploads/2020/08/AN_232R-01_Bit_Bang_Mode_Available_For_FT232R_and_Ft245R.pdf).

The published CSVs contain response metadata and comparison results only. The original bench logs, vendor binaries and local REA bundles are retained privately. The findings concern the tested 2.16 unit. Physical board inspection or a matching program-memory image is still required to identify the controller firmware architecture.


## Passive SCLTEST / SDATEST capture

On 22 December 2026, the EH-203 v2.16 was monitored through FT232R GPIO inputs connected to TP6 (candidate SCL) and the board point marked SDATEST (candidate SDA). All GPIO directions were inputs. No I²C command was transmitted and no controller setting was changed.

The earlier captures made at nominal 640 kHz and above have irregular sample delivery and cannot be treated as complete bus recordings. They produced apparent addresses `0x68` and `0x50`, but the `0x50` observation is consistent with a missing clock pulse in the same `0x68` exchange. It is not evidence for a separate EEPROM.

A passive capture at nominal 1.655 MHz with FT232R divider 29 recorded two repeated transfers. Each contained 91 observed SCL pulses and the sequence `D0 00`, repeated START, `D1`, seven data bytes, then STOP. The 7-bit address candidate is `0x68`. The two reads began `D1 56 B6 80 81 80 80 80` and `D1 00 B7 80 81 80 80 80`. The seconds-like byte changed from `56` to `00` while the next byte changed from `B6` to `B7` across the minute boundary. This repeatable pattern supports a clock/calendar device at address `0x68`. Exact component identity and the meaning of the upper data bits are unknown. The captured final clock sequence does not show a separately decoded terminal NACK, so the byte values should be treated as observations rather than a complete validated RTC read.

FT232R sampling is lossy and irregular at the tested higher settings. The nominal sample rate is generated from a divider, but the effective rate and coverage were not independently validated. These results identify a strong address and time-like read pattern, not an exact RTC model. A clear photograph of the device marking or a recording from a logic analyzer is needed to identify the chip conclusively. The earlier `0x50` EEPROM hypothesis is withdrawn.

The passively recorded sample files and device serial identifier are retained locally and are not published. No processor or firmware image was identified by these measurements.
