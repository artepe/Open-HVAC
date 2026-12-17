"""Offline replay of the bounded ID 13 experiment. Never opens a serial port."""
from __future__ import annotations

import json
from pathlib import Path

from ouman_native.eh203 import response
from ouman_native.protocol import ProtocolError, checksum, read_request
from .eh203_capture import SETTINGS
from .eh203_trial import trial


class Simulator:
    """Only identity and ID 13 traffic. Unused reference slots are synthetic."""

    def __init__(self):
        path = Path(__file__).parents[1] / "tests/fixtures/ouman_eh203/physical_218.json"
        sample = json.loads(path.read_text())
        self.blocks = {r["id"]: response(bytes.fromhex(r["rx"]), r["id"])
                       for r in sample["frames"] if r["id"] in (1, 13)}
        self.reference = dict.fromkeys((*SETTINGS, 17), bytes(31)) | self.blocks
        self.frames = []

    def exchange(self, tx: bytes) -> bytes:
        if tx in (read_request(1), read_request(13)):
            address = tx[4]
            data = self.blocks[address]
        elif (len(tx) == 37 and tx[:5] == bytes.fromhex("02 82 21 00 0d")
              and tx[-1] == checksum(tx[1:-1])):
            address = 13
            self.blocks[address] = tx[5:-1]
            data = b""
        else:
            raise ProtocolError("Unexpected simulated request")
        body = bytes((2, 2 + len(data), 0, address)) + data
        rx = b"\x02" + body + bytes([checksum(body)])
        self.frames.append({"tx": tx.hex(" "), "rx": rx.hex(" ")})
        return rx

    def experiment(self):
        result = trial(self.exchange, self.reference, self.reference.copy())
        return {"source": "simulation only", **result, "frames": self.frames}


if __name__ == "__main__":
    print(json.dumps(Simulator().experiment(), indent=2))
