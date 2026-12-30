"""Local Airfi snapshots and explicit, single-setting writes."""
import argparse
import json
import os
from pathlib import Path
import time

if (Path(__file__).parents[1] / "advanced/fieldbus").is_dir():  # Standalone Advanced package
    from tools.advanced.fieldbus.modbus import Client, ModbusError
else:
    from custom_components.ouman_ouflex.modbus import Client, ModbusError
from .airfi import PRESETS, change, snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=502)
    parser.add_argument("--unit", type=int, default=1)
    parser.add_argument("--set", choices=["fan_level", *PRESETS], dest="key")
    parser.add_argument("--expected", type=int)
    parser.add_argument("--value", type=int)
    parser.add_argument("--backup", type=Path, help="New file for the original ten presets")
    parser.add_argument("--confirm", action="store_true", help="Allow exactly one requested write")
    args = parser.parse_args()
    if args.backup is not None:
        if args.key not in PRESETS:
            parser.error("--backup is only for motor presets")
        if args.backup.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
            parser.error("Choose a backup path outside this checkout")

    def save(values):
        fd = os.open(args.backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(values, file, indent=2)
            file.flush()
            os.fsync(file.fileno())

    try:
        client = Client(args.host, args.port, args.unit, timeout=3)
        if args.key:
            change(client, args.key, args.value, expected=args.expected,
                   confirmed=args.confirm, backup=save if args.backup else None)
            # Some installations reselect the panel level after an immediate confirmation.
            time.sleep(12)
        elif args.confirm or args.value is not None or args.expected is not None:
            parser.error("Use --set to name the fan setting")
        result = snapshot(client)
        print(json.dumps(result, indent=2, sort_keys=True))
        if args.key and (result[args.key] != args.value or
                         (args.key == "fan_level" and result["fan_request"] != args.value) or
                         (args.key in PRESETS and not result["separate"])):
            parser.error("The unit later reported a different value. No retry was sent")
    except (ValueError, OSError, ModbusError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
