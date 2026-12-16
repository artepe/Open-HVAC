"""Send F1345 measurements from an already open Service Pro session to HA."""
from __future__ import annotations

import argparse
import ipaddress
import json
from pathlib import Path
import socket
import sys
import time

from f1345_points import FIELDS
from nibe_emmy import Service


def packet(service):
    status = service.session()
    if not status or status["failed"] or status["error"] or not (
        status["identity"].get("product", "").startswith("F1345")
    ):
        raise RuntimeError("Open a working F1345 session in Service Pro first")
    ids = [r for r in FIELDS if r in service.regs]
    if not ids:
        raise ValueError("No matching F1345 registers")
    values = {r: service.value(r, raw)["value"]
              for r, raw in service.read(ids).items() if r in ids}
    return json.dumps({"model": "F1345", "time": time.time(), "values": values},
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=10134)
    parser.add_argument("--app", type=Path, default=Path.home() / "Desktop/OpenHVAC Service Pro NIBE.app")
    parser.add_argument("--data", type=Path,
                        default=Path.home() / "Library/Application Support/OpenHVAC Service Pro NIBE")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.destination.is_multicast or args.destination.is_unspecified:
        parser.error("Use a single HA IPv4 address and UDP port 1024–65535")
    service = Service(args.app / "Contents/Resources/Service", args.data)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        while True:
            try:
                sender.sendto(packet(service), (str(args.destination), args.port))
            except (OSError, RuntimeError, ValueError) as err:
                print(f"F1345 relay: {err}", file=sys.stderr)
                if args.once:
                    return 1
            if args.once:
                return 0
            time.sleep(20)


if __name__ == "__main__":
    sys.exit(main())
