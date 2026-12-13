"""OpenHVAC Thermia Service Studio. Run 'demo' without hardware."""
import argparse
from pathlib import Path
import runpy
import sys
import tempfile
import time

TOOLS = Path(__file__).resolve().parent
MODULE = TOOLS.parent / "modules" / "thermia-genesis"
COMMANDS = {
    "diagnostics": TOOLS / "thermia_flight_recorder.py",
    "monitor": TOOLS / "thermia_monitor.py",
    "meter": TOOLS / "thermia_meter.py",
    "mqtt": MODULE / "thermia_mqtt.py",
    "curve": TOOLS / "thermia_curve_write.py",
    "simulator": TOOLS / "thermia_simulator.py",
}


def populate(path):
    from thermia_flight_recorder import CATALOG, database, save
    db = database(path)
    now = time.time()
    try:
        for i in range(60):
            values = {"compressor_rpm": 1650 + 25 * (i % 16), "brine_in": 4.5,
                      "brine_out": 1.2, "condenser_in": 31, "condenser_out": 36,
                      "meter_energy": 1120 + i / 10, "inverter_alarm": int(30 <= i < 35)}
            for fc, address, name, _, _, unit in CATALOG:
                if name in values:
                    save(db, dict(time=now - (59 - i) * 5, fc=fc, address=address,
                                  name=name, raw=None, value=values[name], unit=unit,
                                  quality="response_received", latency_ms=0))
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["demo", *COMMANDS])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "demo":
        from thermia_monitor import serve
        demo = argparse.ArgumentParser()
        demo.add_argument("--port", type=int, default=8765)
        options = demo.parse_args(args.args)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.sqlite"
            populate(path)
            serve(path, options.port, demo=True)
        return
    script = COMMANDS[args.command]
    sys.path.insert(0, str(script.parent))
    sys.argv = [str(script), *args.args]
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
