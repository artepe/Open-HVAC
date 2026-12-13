"""Read a Mega/Mega Eco Genesis 14.00 Current limiter over Modbus TCP."""
import argparse
import json
import socket
import time

from thermia_readonly import ModbusException, read


def decode(words, energy):
    """Thermia ACME01UG0702 pp. 15, 37. Address 82 is unrelated."""
    if len(words) != 13 or len(energy) != 2:
        raise ValueError("Incomplete meter snapshot")
    if any(w >= 0x7FFF for w in words[:9]):
        raise ValueError("Invalid current or voltage reading")
    if 0x7FFF in words[9:] or all(w == 0xFFFF for w in energy):
        raise ValueError("Meter returned a reserved or ambiguous value")
    # Keep both words of the cumulative counter unsigned.
    signed = [w if w < 0x8000 else w - 65536 for w in words[9:]]
    result = {}
    for i, phase in enumerate(("l1", "l2", "l3")):
        result[phase + "_a"] = words[i] / 100
        result[phase + "_neutral_v"] = words[3 + i] / 100
        result[phase + "_w"] = signed[i]
    for i, pair in enumerate(("l1_l2", "l2_l3", "l3_l1")):
        result[pair + "_v"] = words[6 + i] / 10
    result["power_w"] = sum(signed[:3])
    result["meter_kwh"] = signed[3]
    result["total_kwh"] = ((energy[1] << 16) | energy[0]) / 10
    return result


def snapshot(sock, unit):
    version = read(sock, unit, 1, 4, 57, 2)
    if version != [14, 0]:
        raise ValueError(f"Expected Genesis 14.00, received {version}")
    time.sleep(0.25)
    phases = read(sock, unit, 2, 4, 69, 13)
    time.sleep(0.25)
    energy = read(sock, unit, 3, 4, 83, 2)
    return decode(phases, energy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("--unit", type=int, required=True)
    parser.add_argument("--port", type=int, default=502)
    args = parser.parse_args()
    if not 1 <= args.unit <= 247 or not 1 <= args.port <= 65535:
        parser.error("Use a unit from 1 to 247 and a port from 1 to 65535")
    try:
        with socket.create_connection((args.host, args.port), timeout=3) as sock:
            print(json.dumps(snapshot(sock, args.unit), sort_keys=True))
    except (ModbusException, OSError, ValueError) as exc:
        parser.exit(1, f"Meter unavailable: {exc}\n")


if __name__ == "__main__":
    main()
