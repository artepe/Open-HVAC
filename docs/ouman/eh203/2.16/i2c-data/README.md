# Derived passive I²C analysis data

These files are derived from passive FT232R captures of one EH-203 2.16 unit
on 22 December 2026. They contain decoded events and metadata, not raw capture
files. Sampling completeness is unknown; short or ambiguous fragments remain
marked `CORRUPTED_CAPTURE` or `UNKNOWN` and were not repaired by inference.

## Findings represented here

- 20 probable reads at 7-bit address `0x68` select register `0x00` and return
  seven clock-like bytes. The final acknowledgement remains unresolved.
- No valid read or write of the 24C08 EEPROM was decoded. Coverage is 0/1024;
  the image is entirely unknown, not empty.
- `capture_quality.json` records transfer lengths, delivery rates, incomplete
  runs and observed USB status summaries. Raw-capture SHA-256 values are
  omitted from this public copy.
- The RS-232 comparison is based on archived sessions. No physical query was
  sent during this I²C investigation.

## Files

| File | Contents |
| --- | --- |
| `i2c_events.csv` | START/STOP-delimited decoded phases, including rejected fragments |
| `i2c_addresses.csv` | Address candidates and status counts |
| `i2c_sequences.csv` | Repeated event-sequence summaries |
| `rtc_registers.csv` | Observed register bytes, masks and cautious interpretations |
| `eeprom_observed.csv` | Full 1 KiB address range; every byte remains unknown |
| `eeprom_image.json`, `eeprom_known.mask`, `eeprom_coverage.json` | Sparse image representation, byte mask and coverage summary |
| `rs232_comparison.csv`, `clock_pairs.csv` | Offline comparison with archived serial observations |
| `throughput.csv`, `capture_quality.json` | Capture delivery metrics and quality caveats |
| `SHA256SUMS` | Checksums of the published files in this directory, excluding this manifest |

The original USB recordings, per-input hashes, and private serial logs remain
local. These results do not establish EEPROM settings layout or processor
firmware behavior.
