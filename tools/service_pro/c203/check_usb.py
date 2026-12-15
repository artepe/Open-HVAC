"""Read C203 once over the COM5 Mini USB service interface. Read commands only."""
import argparse
import time
from pathlib import Path

from c203_usb import Service, ports

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--map-dir", type=Path, required=True, help="folder with c203.json from c203_map.py")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--port", help="default: the only 2764:1770 port")
    p.add_argument("--all", action="store_true", help="all 749 mapped points (about 2 minutes)")
    args = p.parse_args()
    found = [x["port"] for x in ports()]
    port = args.port or (found[0] if len(found) == 1 else None)
    if not port:
        raise SystemExit("C203 COM5 port not found or ambiguous: %s" % found)
    service = Service(args.map_dir, args.output)
    try:
        job = service.handle("read", dict(mode="all" if args.all else "quick", port=port))
        while job["running"]:
            print(job, flush=True)
            time.sleep(2)
            job = service.handle("status", {})
        result = service.handle("result", {"mode": "latest"})
        print({k: v for k, v in result.items() if k not in ("rows", "log")})
        if job["error"]:
            raise SystemExit(1)
    finally:
        service.close()
