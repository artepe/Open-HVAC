"""EH-800B 3.1.3. Capture, edit and replay an L1 project. Only apply can change a setting."""
import argparse
import json
import os
from pathlib import Path

from .device import apply_one, capture, open_service, verify_live
from .project import Source, export, unique


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("capture", "Read a private snapshot over USB and create the offline editor"),
        ("build", "Compile a saved project and replay saved data offline"),
        ("check", "Compare the source curve and identity with the controller, read only"),
        ("apply", "Write one confirmed curve property to flash. Never writes programs or firmware"),
    ):
        cmd = actions.add_parser(name, help=description, allow_abbrev=False)
        if name != "capture":
            cmd.add_argument("source", type=Path, help="Private snapshot directory")
        if name in ("build", "apply"):
            cmd.add_argument("--project", type=Path, required=name == "apply", help="Edited project.json")
        if name in ("build", "capture"):
            cmd.add_argument("--out", type=Path, required=True, help="A new private directory")
        if name != "build":
            cmd.add_argument("--port", required=True, help="Explicit macOS service port")
        if name == "capture":
            cmd.add_argument("--otr", action="store_true", help="Also read the generated trend.otr for comparison")
        if name == "apply":
            cmd.add_argument("--confirm", required=True, help="ID:EXPECTED:REQUESTED in raw tenths")
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == "capture":
        args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        _, device = open_service(args.port)
        src = capture(device, args.out / "input", args.otr)
        print(json.dumps(export(src, args.out / "work", src.profile()), indent=2))
        return
    src = Source.load(args.source)
    if args.action == "check":
        _, device = open_service(args.port)
        verify_live(src, device)
        print("Matched controller, L1 curve type, five pairs of coordinates and both limits. No writes.")
        return
    project = (json.loads(args.project.read_text("utf-8"), object_pairs_hook=unique)
               if args.project else src.profile())
    if args.action == "build":
        print(json.dumps(export(src, args.out, project), indent=2))
        return
    service, device = open_service(args.port)
    print(json.dumps(apply_one(src, project, args.confirm, service, device)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, ImportError) as err:
        raise SystemExit(f"EH-800B: {err}") from err
