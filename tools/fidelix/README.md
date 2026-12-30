# Fidelix FX-3000-C

An alarm can stay active after acknowledgement. It can also return to normal
while it still awaits acknowledgement. We observed both combinations in the
signed-in operator interface of an FX-3000-C over Ethernet.

This offline tool counts each combination in a saved list. It can also
compare two sets of displayed measurements. It runs locally with Python 3.10+
and the standard library. It has no controller connection or write commands.

## Try it

Run from the repository root. The demo uses fictional input.

```sh
python3 -m tools.fidelix --demo
```

With your own records, use either option or both. Store the files outside
the checkout.

```sh
python3 -m tools.fidelix --alarms ~/alarms.csv --measurements ~/measurements.csv
```

The JSON contains counts only. The alarm totals overlap. An active alarm
awaiting acknowledgement contributes to both `active` and `unacknowledged`.
The four combinations partition the input rows. A filtered list describes
only its visible rows. An empty file cannot establish that a site is clear.

For measurements, `values_changed` compares displayed decimal numbers.
`modes_changed` counts changes of control mode independently. A reading can
stay the same when control passes from automatic to manual. Neither count
confirms the physical state of equipment.

## Input format

These are Open-HVAC transcription formats for the Finnish operator lists.
There is no dependency on a particular vendor export function. Use UTF-8,
with or without a BOM, and semicolon-separated fields. Quote labels that
contain semicolons. Use a single station per file. Keep original identifiers,
times, and readings private.

**Alarms** use the following columns in order.

```text
Asema;Listan lukuaika (EET);Pistetunnus;Säätimen selite;Tila;Ohjaustapa;Kuittaustila;Ryhmä;Pisteen aikaleima;Prioriteetti
```

- Use one list retrieval time in `DD.MM.YYYY HH:MM:SS` format. Put the zone
  in the header, either `(EET)` or `(EEST)`. A point's own timestamp may
  be older and cannot establish the duration of a fault.
- Activity uses `Hälytys`, `Normaali` or `Normaalitila`. Acknowledgement uses
  `Kuitattu` or `Kuittaamatta`. Modes are `Auto`, `Ohjelma` or `Käsi`.
- Group, priority, description and point timestamp are ignored in the counts.

**Measurements** start with `pistetunnus;selite` followed by two column
headings in `YYYY-MM-DD HH:MM:SS EET` or `YYYY-MM-DD HH:MM:SS EEST` format.
Each cell after the label contains a number, an optional single-token unit
and a mode, for example `-5,0 °C Auto`. Decimal commas and dots are equivalent.
The displayed number is already scaled.

Both formats require one nonempty point key per row with no duplicates.
The tool rejects incomplete rows, unknown states, changed units and
unordered measurement times. If either input fails, no JSON is emitted.

## What has been verified

The import was checked privately against manually recorded lists from a
physical controller. The checked-in examples and tests use synthetic data.
The operator menu offered acknowledgement for an individual alarm. No
acknowledgement was sent and no settings were changed. Live acquisition,
external acknowledgement and a programming session remain unverified.

- [Fidelix alarm handling](https://docs.fidelix.com/academy/basics_fx3000c/fx3000c_programming_basics4.html)
  explains why an alarm's value and its acknowledgement must be kept separate.
- For an existing IEC observation, `tools.fidelix.alarm_state(active, lock_state)`
  combines an independent boolean with a
  [GetLockStateF result](https://support.fidelix.com/en/knowledgebase/fidelix-iec-functions).
  Codes 0, 1 and 2 represent automatic, program and manual control.
  An unacknowledged alarm adds 10. Missing or unknown codes return `None`.
  The CSV reader uses the displayed states directly.
- Fidelix documents [FX-Editor and OpenPCS](https://docs.fidelix.com/iec/fx-editor.html)
  for application development. An IEC function in a controller program
  does not establish a remote API. A future Modbus reader would require
  an [enabled server](https://support.fidelix.com/fi/knowledge/modbus_server_slave_introduction)
  and the project's published point map. Point names alone do not establish
  register addresses.
