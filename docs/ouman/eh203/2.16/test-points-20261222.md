# EH-203 2.16 board test points, 22 December 2026

[Bench report](README.md) · [Earlier RS-232 measurements](transport-20261221.md)

On one EH-203 running 2.16, two passive captures of bus activity within the
same recording showed a register selection followed by a read at I²C address
**`0x68`**. The device could be a real-time clock. Its part number and the
meaning of the returned bytes remain unknown. The recordings do not establish
the presence of an EEPROM, the processor type or the bootloader.

## Two reads at register zero

The FT232R sampled TP6 (SCL candidate) on RXD/D1 and SDATEST on CTS/D3.
All GPIO pins were inputs. The adapter sent no bus commands. A write direction
in the table describes activity already on the board.

| Start sample in div29 (zero-based) | Before repeated START | After repeated START, up to STOP |
| ---: | --- | --- |
| 7,622,313 | `D0 00` | `D1 56 B6 80 81 80 80 80` |
| 8,956,525 | `D0 00` | `D1 00 B7 80 81 80 80 80` |

The decoder detected SDA edges while SCL was high for START and STOP.
It sampled SDA on rising SCL edges and grouped eight bits, most significant
first, with a ninth acknowledgement bit. Both address bytes shift right
to `0x68`. The low bit changes from write (`D0`) to read (`D1`).
Both first phases had 19 rising edges, including one extra edge before
the repeated START. Both read phases had 72. All decoded ninth bits were
low, even on the last byte where a final NACK would normally be expected.
Treat the payloads as tentative. No independent panel time was recorded
to validate a clock interpretation.

### Why the earlier EEPROM inference was withdrawn

In the repeat recording, the two apparent `A0` address bytes at samples
566,814 and 649,682 left only seven and eight further bits respectively
before another START. Neither yielded a complete next byte with an ACK.
Missed clock edges can change the decoded address. Neither occurrence
establishes a separate device at `0x50`. The boot fragment `D0 04 0C`
also ended without a captured STOP.

## Passive two-channel recordings

Counts include both rising and falling edges. The last two columns count
decoded address bytes followed by a low ninth bit, including fragments.
A single register read can contribute two address bytes.

| Recording | Samples | SCL edges | SDA edges | `0x68` | `0x50` |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 8,371,803 | 96 | 28 | 0 | 0 |
| boot | 12,399,237 | 156 | 58 | 1 | 0 |
| repeat | 9,568,256 | 636 | 170 | 2 | 2 |
| fast | 20,796,869 | 92 | 32 | 0 | 0 |
| rate3 | 26,553,348 | 310 | 118 | 2 | 0 |
| rate1 | 20,602,596 | 200 | 74 | 1 | 0 |
| div29 | 12,976,128 | 364 | 92 | 4 | 0 |
| div21 | 19,988,480 | 0 | 0 | 0 | 0 |

USB throughput varied and some transitions may be missing. These counts
cannot establish the physical clock rate. A separate TP6-only recording
showed 572 transitions in 5,832,757 samples over 40.43 seconds. Of 286 low
pulses, 231 lasted four or five samples. UART decoding of TP6 yielded
isolated bytes and no valid native frame.

## TP11 and TP12 UART trial

The reported connections were adapter RXD to TP11 and TXD to TP12 with
common ground. TP15 EN remained open. Pin functions and voltage levels
were not independently verified.

- Passive 8N1 listening for ten seconds each at 2400, 4800, 9600, 19200,
  38400 and 115200 baud returned zero bytes.
- Two 4800 baud identity reads (`02 81 02 00 01 84`) returned zero data
  bytes. The direct USB trial recorded 245 status-only packets (`01 60`).
  No controller settings were written.

These results apply to the tested wiring. Whether TP11 and TP12 share
the external RS-232 UART remains open. Raw recordings and adapter
identifiers remain private.
