"""Open-HVAC Advanced. Start services explicitly, one controller or simulation at a time."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
SERVICE = "tools/service_pro/service/"
COMMANDS = {
    "studio": ("Local Ouflex editor and simulated plant", "tools/advanced/workbench.py"),
    "ouflex": ("Check, run or compile an Ouflex application", SERVICE + "ouflex_app.py"),
    "plant": ("Simulate the three-circuit plant", SERVICE + "ouflex_plant.py"),
    "points": ("Ouflex / Ouflex A reviewed application settings", "-m", "tools.advanced.points"),
    "compiler": ("Audit, simulate or compile a legacy graph", SERVICE + "ouflex_compiler.py"),
    "c203": ("1.5.4 USB or RTU service settings", "tools/advanced/console.py", "c203"),
    "s203": ("16M 3.0.10 USB service settings", "tools/advanced/console.py", "s203"),
    "eh800": ("EH-800B 3.1.3 heating catalogue on macOS", "tools/advanced/console.py", "eh800"),
    "eh800-l1": ("EH-800B L1 curve, weekly file and offline replay", "-m", "tools.eh800"),
    "eh800-display": ("EH-800B display editor from local files", "-m", "tools.eh800.display"),
    "eh800-pi": ("Read-only EH-800B PI comparison and valve trace", "-m", "tools.eh800.pi"),
    "eh800-verify": ("Check the 33 local EH-800B exports byte for byte", "-m", "tools.eh800.verify"),
    "eh203": ("RS-232 panel and simulator", "-m", "tools.eh203_panel"),
    "airfi": ("Model 60 level and motor presets", "-m", "tools.airfi"),
    "f1345": ("NIBE EMMY COM service settings on macOS", "tools/advanced/console.py", "f1345"),
    "f1355": ("NibeGW settings and preview", "modules/nibe-f1355/nibe_write.py"),
    "nibe": ("S1255 and F1355 local dashboard", "tools/nibe_wifi/server.py"),
    "thermia": ("Mega recorder and Genesis 12 settings", "-m", "tools.thermia"),
    "mango": ("Mango R290 via existing Home Assistant entities", "tools/advanced/mango.py"),
    "daikin": ("EWYE-CZ recording and demo", "-m", "tools.daikin"),
    "fidelix": ("FX-3000-C saved records", "-m", "tools.fidelix"),
    "desk": ("Offline Service Desk report", "-m", "tools.service_desk"),
}


def main(args):
    if not args or args[0] in ("-h", "--help", "list"):
        print("Open-HVAC Advanced   /   Local tools\n")
        for key, (title, *_) in COMMANDS.items():
            print(f"  {key:10s} {title}")
        print("\nStart with python advanced.py studio or python advanced.py TOOL --help")
        print("Use Home Assistant for EH-800, Ouflex mapped settings and Modbus TCP targets.")
        print("Read the model guide before connecting. The native EH-201/V serial link is read-only.")
        return 0
    key, *params = args
    if key not in COMMANDS:
        raise SystemExit("Unknown tool. Use python advanced.py list")
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("Open a terminal in the folder containing advanced.py first")
    if key == "eh203" and "--allow-writes" not in params and "--read-only" not in params:
        params.append("--read-only")
    # Keep USB libraries and the compiler's local module names in separate processes.
    return subprocess.call([sys.executable, "-B", *COMMANDS[key][1:], *params], cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
