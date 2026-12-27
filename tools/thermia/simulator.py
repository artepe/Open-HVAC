"""A pump with made-up values on this computer only. Run with python -m tools.thermia.simulator."""
import argparse
import socketserver
import struct
import threading

from .modbus import read_exact
from .points import VERSIONS, inventory

RUNNING = {
    (4, 1): 4, (4, 5): 3600, (4, 7): 7850, (4, 8): 3010, (4, 9): 3520, (4, 10): 120, (4, 11): -210,
    (4, 12): 3490, (4, 13): -1200, (4, 15): 5230, (4, 16): 4710, (4, 17): 4970, (4, 18): 3550,
    (4, 39): 6500, (4, 44): 7200, (4, 49): 21480, (4, 51): 3920, (4, 53): 85, (4, 54): 6000,
    (4, 122): 3710, (4, 123): 3700, (4, 124): -650, (4, 125): 540, (4, 126): 320, (4, 127): 555,
    (4, 128): 2160, (4, 129): 3390, (4, 130): -110, (4, 315): 4150, (4, 319): 38,
    (2, 199): 1, (2, 218): 1, (2, 225): 1, (3, 71): 9000, (3, 72): 7000, (3, 73): 11000,
    (3, 3): 5500, (3, 4): 2000, (3, 5): 2000, (3, 16): 1700, (3, 22): 4500, (3, 23): 5300,
    **{(3, 6 + i): 2200 + 400 * i for i in range(7)}, **{(4, 20 + i): 2000 - 1000 * i for i in range(7)},
}
# The pump loses contact with its inverter: class A, the sum alarm, the cause and a stop
ALARM = {(2, 0): 1, (2, 66): 1, (2, 75): 1, (2, 199): 0, (2, 225): 0, (4, 5): 0, (4, 54): 0}


class Simulator(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, version="12", port=0):
        self.registers = {(row["fc"], row["address"]): 0 for row in inventory(version)}
        major, _, minor = version.partition(".")
        software = {(4, first + i): int(part or 0) for first in (57, 311)
                    for i, part in enumerate((major, minor, 0))}
        self.set({**RUNNING, **software})
        super().__init__(("127.0.0.1", port), Handler)

    def set(self, values):
        self.registers.update({key: value & 0xFFFF for key, value in values.items()
                               if key in self.registers})

    def reply(self, fc, address, count):
        """Answer one request. In a change (FC06), `count` is the new value."""
        if fc == 6:
            if (3, address) not in self.registers:
                return bytes((fc | 128, 2))
            self.registers[3, address] = count
            return struct.pack(">BHH", fc, address, count)
        if fc not in (1, 2, 3, 4):
            return bytes((fc | 128, 1))
        if not 1 <= count <= (2000 if fc <= 2 else 125):
            return bytes((fc | 128, 3))
        try:
            values = [self.registers[fc, i] for i in range(address, address + count)]
        except KeyError:
            return bytes((fc | 128, 2))
        if fc <= 2:
            bits = sum(value << i for i, value in enumerate(values))
            data = bits.to_bytes((count + 7) // 8, "little")
        else:
            data = struct.pack(f">{count}H", *values)
        return bytes((fc, len(data))) + data


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            while True:
                transaction, _, length, unit = struct.unpack(">HHHB", read_exact(self.request, 7))
                fc, *rest = read_exact(self.request, length - 1)
                pdu = (self.server.reply(fc, *struct.unpack(">HH", bytes(rest)))
                       if len(rest) == 4 else bytes((fc | 128, 1)))
                self.request.sendall(struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu)
        except OSError:
            pass  # The client closed the connection


def main():
    cli = argparse.ArgumentParser(prog="python -m tools.thermia.simulator", description=__doc__)
    cli.add_argument("--port", type=int, default=15020)
    cli.add_argument("--map", choices=VERSIONS, default="12")
    cli.add_argument("--alarm-after", type=float, metavar="SECONDS", help="stop with an alarm")
    args = cli.parse_args()
    with Simulator(args.map, args.port) as pump:
        print(f"Simulated pump at 127.0.0.1 port {args.port}. Stop with Ctrl+C.", flush=True)
        if args.alarm_after is not None:
            timer = threading.Timer(args.alarm_after, pump.set, [ALARM])
            timer.daemon = True
            timer.start()
        try:
            pump.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
