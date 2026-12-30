"""Summarize locally recorded FX lists. The output contains aggregate counts only."""

import argparse
import csv
import io
import json

from . import ALARM_HEADER, read_alarms, read_measurements


def demo():
    # Entirely fictional. Both examples intentionally separate two independent states.
    alarms = io.StringIO(
        ";".join(ALARM_HEADER) + "\n"
        "Demo;01.01.2000 12:00:00;X;;Hälytys;Auto;Kuitattu;;;\n"
        "Demo;01.01.2000 12:00:00;Y;;Normaali;Ohjelma;Kuittaamatta;;;\n"
    )
    measurements = io.StringIO(
        "pistetunnus;selite;2000-01-01 11:00:00 EET;2000-01-01 12:00:00 EET\n"
        "Z;;-5,0 °C Auto;-5.0 °C Ohjelma\n"
    )
    return {"alarms": read_alarms(alarms), "measurements": read_measurements(measurements)}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true", help="use built-in fictional lists")
    cli.add_argument("--alarms", metavar="CSV", help="single Finnish alarm list")
    cli.add_argument("--measurements", metavar="CSV", help="two dated measurement columns")
    args = cli.parse_args(argv)
    has_input = args.alarms is not None or args.measurements is not None
    if args.demo and has_input:
        cli.error("Use --demo on its own.")
    if not args.demo and not has_input:
        cli.error("Supply at least one CSV file or use --demo.")
    result = demo() if args.demo else {}
    for key, path, parse in (
        ("alarms", args.alarms, read_alarms),
        ("measurements", args.measurements, read_measurements),
    ):
        if path is None:
            continue
        try:
            with open(path, encoding="utf-8-sig", newline="") as stream:
                result[key] = parse(stream)
        except (OSError, UnicodeError, csv.Error):
            cli.error(f"Cannot read {key}. Check the file, CSV quoting and UTF-8 encoding.")
        except ValueError as exc:
            cli.error(f"Invalid {key}. {exc}.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
