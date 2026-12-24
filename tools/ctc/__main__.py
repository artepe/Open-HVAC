"""Read a CTC heat pump over Modbus TCP.

Only the experimental "set" command changes anything in the pump.
"""
import argparse
import json
import sys
from pathlib import Path

from tools.thermia.writer import note

from .ctc_bms import (LIMITS, alarms, change, choices, decode, documented, in_use, read, registers,
                      span)
from .modbus import Client, ModbusError


def arguments(argv=None):
    cli = argparse.ArgumentParser(prog="python -m tools.ctc", description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    pump = argparse.ArgumentParser(add_help=False)
    pump.add_argument("host", help="IP address of the pump")
    pump.add_argument("--port", type=int, default=502)
    pump.add_argument("--unit", type=int, choices=range(1, 256), default=1, metavar="1-255")

    commands.add_parser("alarms", parents=[pump], help="show the active alarms")
    commands.add_parser("snapshot", parents=[pump], help="show the readings that are in use")
    commands.add_parser("settings", parents=[pump], help="show the settings that are in use")
    sub = commands.add_parser("set", parents=[pump], help="change one setting (experimental)")
    sub.add_argument("setting", choices=LIMITS, metavar="setting", help="see the settings command")
    sub.add_argument("value", help="the new value")
    sub.add_argument("--expect", required=True, metavar="VALUE",
                     help="the present value: nothing is written if the pump has another one")
    sub.add_argument("--journal", type=Path, default=Path("ctc-writes.jsonl"),
                     help="file that lists the changes (default: %(default)s)")
    sub = commands.add_parser("scan", parents=[pump], help="save every register in the list")
    sub.add_argument("file", type=Path)
    sub = commands.add_parser("catalog", help="search the register list without a pump")
    sub.add_argument("text", nargs="?", default="")
    return cli.parse_args(argv)


def used(client):
    """The registers in use. This is the first request, so it also tells if the pump answers."""
    try:
        found = in_use(client)
    except OSError as error:
        raise ConnectionError(f"No answer from {client.host} port {client.port} ({error}). Check "
                              "the address and that the pump's display has Modbus TCP in "
                              "Installer / Define / Remote Control.") from None
    if not found:
        raise ValueError("The display does not tell which registers are in use.")
    return found


def show_alarms(client):
    used(client)
    found = alarms(client)
    if found is None:
        raise ValueError("The display does not give its alarms.")
    for title, texts in zip(("alarms", "information texts"), found):
        print(f"Active {title}: {len(texts)}")
        for text in texts:
            print("  " + text)


def snapshot(client):
    found = [register for register in used(client) if register.number >= 62000]
    words = read(client, {address for register in found for address in register.addresses})
    for register in found:
        print(f"{register.name:<58}{register.shown(decode(register, words))}")


def settings(client):
    found = [register for register in used(client) if register.number < 62000]
    words = read(client, {address for register in found
                          for address in (register.number, *register.limits)})
    print(f"{'Setting':<28}{'Now':<12}Can be set to")
    others = []
    for register in found:
        now, allowed = register.shown(decode(register, words)), span(register, words)
        if allowed:
            print(f"{register.key:<28}{now:<12}{choices(register, allowed)}")
        else:
            others.append(f"{register.key:<28}{now:<12}{register.name}")
    print("\nSettings that this program does not change", *others, sep="\n")


def scan(client, path):
    if path.exists():
        raise ValueError(f"{path} exists already. Choose another name.")
    count = len(used(client))
    alarms(client)  # The display fills the lists of alarms only when it is asked for them
    words = read(client, documented())
    path.write_text(json.dumps({"document": "16260016-3", "words": dict(sorted(words.items()))},
                               indent=1), encoding="utf-8")
    print(f"{len(words)} of {len(documented())} addresses answered, {count} registers in use")


def set_value(client, args):
    """Change one setting. Return True when the pump confirms the new value."""
    row = {}

    def sending(register, before, target):
        row.update(setting=register.key, register=register.number,
                   before=register.value(before), value=register.value(target))
        note(args.journal, **row, result="sending")

    try:
        done = change(client, args.setting, args.value, args.expect, sending)
    except KeyboardInterrupt:
        if row:  # The change may have been sent, so this belongs in the journal
            note(args.journal, **row, result="unknown", answer="interrupted", after=None)
        raise
    show = done.register.shown
    if not row:
        print(f"{args.setting} is already {show(done.before)}. Nothing was written.")
        return True
    if done.after is None:
        result = "unknown"
        print(f"The change was sent, but its result is not known ({done.answer}). "
              f"Check {args.setting} on the pump's display.")
    elif done.after == done.sent:
        result = "confirmed"
        print(f"{args.setting} is now {show(done.after)} (was {show(done.before)}). "
              "Check it on the pump's display.")
    else:
        result = "not confirmed"
        print(f"{args.setting} was not confirmed ({done.answer}). "
              f"The pump has {show(done.after)}.")
    note(args.journal, **row, result=result, answer=done.answer,
         after=done.register.value(done.after))
    return result == "confirmed"


def catalog(text):
    for register in registers().values():
        line = f"{register.number}  {register.key:<34}{register.name}"
        if text.casefold() in line.casefold():
            print(f"{line} {register.unit}".rstrip() + f"  ({', '.join(register.products)})")


def main(argv=None):
    args = arguments(argv)
    if args.command == "catalog":
        return catalog(args.text)
    client = Client(args.host, args.port, args.unit)
    if args.command == "set":
        return not set_value(client, args)
    if args.command == "scan":
        return scan(client, args.file)
    return {"alarms": show_alarms, "snapshot": snapshot, "settings": settings}[args.command](client)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Stopped")
    except (OSError, ValueError, ModbusError) as error:
        sys.exit(str(error))
