"""Create a private offline Service Desk page from saved Open-HVAC records."""
import argparse
from contextlib import ExitStack
import csv
from pathlib import Path

from tools.release.desk import page
from . import daikin, fidelix, thermia

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new .html file outside the project")
    samples = parser.add_mutually_exclusive_group()
    samples.add_argument("--demo", action="store_true", help="four simulated controllers with editable settings")
    samples.add_argument("--example", action="store_true", help="read-only Daikin, Thermia and Fidelix sample visit")
    parser.add_argument("--thermia", nargs=2, metavar=("BEFORE", "AFTER"), help="two Mega scan JSON files")
    parser.add_argument("--daikin", help="one EWYE-CZ recording CSV")
    parser.add_argument("--alarms", help="one Fidelix alarm list CSV")
    parser.add_argument("--measurements", help="one Fidelix measurement comparison CSV")
    args = parser.parse_args(argv)
    if (args.demo or args.example) == any((args.thermia, args.daikin, args.alarms, args.measurements)):
        parser.error("Choose --demo, --example or one or more recording inputs")
    if args.out.suffix.lower() != ".html":
        parser.error("Choose an HTML output file")
    devices = []
    try:
        with ExitStack() as stack:
            def read(name):
                return stack.enter_context(open(name, encoding="utf-8-sig", newline="")) if name else None

            if args.alarms or args.measurements:
                devices.append(fidelix(read(args.alarms), read(args.measurements)))
            if args.thermia:
                devices.append(thermia(*(read(name) for name in args.thermia)))
            if args.daikin:
                devices.append(daikin(read(args.daikin)))
        if args.example:
            from .example import sample_visit
            devices = sample_visit()
        report = page(lambda name: (ROOT / name).read_bytes(), None if args.demo else devices)
        with args.out.open("xb") as file:
            file.write(report)
    except FileExistsError:
        parser.error("Destination already exists. Choose a new file.")
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError, csv.Error):
        parser.error("Check file permissions, source formats and matching register maps.")
    if args.demo or args.example:
        print("Created a self-contained offline example with simulated data. Open the HTML file in a browser.")
    else:
        print("Created an offline page. Keep recordings and the page private.")


if __name__ == "__main__":
    main()
