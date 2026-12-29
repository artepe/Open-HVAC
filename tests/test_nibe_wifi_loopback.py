"""HTTP to real NibeGW UDP framing, with a loopback-only pump on ephemeral ports."""
from functools import partial, reduce
import http.client
from ipaddress import IPv4Network
import json
from operator import xor
from pathlib import Path
import select
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nibe_wifi"))
import gateway
import server
import station

HOST = "127.0.0.1"
CAPTURE = json.loads((Path(__file__).parent / "fixtures/nibe_f1355_passive_capture.json").read_text())
# Register, initial raw value, new raw value, signed field width in bytes.
CONTROLS = [(47007, 6, 7, 1), (47011, 1, -1, 1), (47398, 210, 218, 2), (47041, 1, 4, 1)]


def checked(body):
    checksum = reduce(xor, body)
    return body + bytes([0xC5 if checksum == 0x5C else checksum])


def reply(command, data):
    data = data.replace(b"\x5c", b"\x5c\x5c")
    return b"\x5c" + checked(bytes([0, 0x20, command, len(data)]) + data)


class Clock:
    """Advance the station's settling and rate-limit timers only."""
    offset = 0
    time = staticmethod(time.time)

    def monotonic(self):
        return time.monotonic() + self.offset

    def sleep(self, seconds):
        self.offset += seconds


class LoopbackTest(unittest.TestCase):
    def setUp(self):
        self.reader, self.writer = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
        for sock in (self.reader, self.writer):
            self.addCleanup(sock.close)
            sock.bind((HOST, 0))
        transport = partial(gateway.nibegw.NibeGW, listen=(HOST, 0), timeout=2,
                            read_port=self.reader.getsockname()[1], write_port=self.writer.getsockname()[1])
        self.clock = Clock()
        for change in (patch.object(gateway, "_NETWORKS", (IPv4Network(HOST + "/32"),)),
                       patch.object(gateway.nibegw, "NibeGW", transport),
                       patch.object(station, "time", self.clock)):
            change.start()
            self.addCleanup(change.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.http = server.make_server(station.Station(self.directory))
        self.addCleanup(self.http.server_close)
        worker = threading.Thread(target=self.http.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.http.shutdown)
        self.values = {reg: old for reg, old, _, _ in CONTROLS}
        self.writes = []

    def respond(self, reg, width, proposed=None):
        """Check each request against the expected wire bytes before replying."""
        ready, _, _ = select.select([self.reader, self.writer], [], [], 2)
        self.assertEqual(ready, [self.reader if proposed is None else self.writer])
        packet, peer = ready[0].recvfrom(1024)
        self.assertEqual(peer, self.receiver)
        address = reg.to_bytes(2, "little")
        if proposed is None:
            self.assertEqual(packet, checked(b"\xc0\x69\x02" + address))
            raw = self.values[reg].to_bytes(width, "little", signed=True)
            data = reply(0x6A, address + raw.ljust(4, b"\0"))
        else:
            field = proposed.to_bytes(width, "little", signed=True).ljust(4, b"\0")
            self.assertEqual(packet, checked(b"\xc0\x6b\x06" + address + field))
            self.writes.append((reg, proposed))
            self.values[reg] = proposed
            data = reply(0x6C, b"\x01")
        self.reader.sendto(data, peer)

    def post(self, path, exchanges=(), expected=200, **fields):
        headers = {"Content-Type": "application/json", "Origin": "http://" + self.http.host,
                   "X-Session": self.http.key}
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=3)
        try:
            conn.request("POST", "/api/" + path, json.dumps(fields), headers)
            # The HTTP handler is running on its own thread. Act as the pump here.
            for exchange in exchanges:
                self.respond(*exchange)
            response = conn.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, expected, result)
            self.assertFalse(select.select([self.reader, self.writer], [], [], 0)[0])
            return result
        finally:
            conn.close()

    def test_all_comfort_controls(self):
        initial = self.post("state")
        connected = self.post("connect", session=initial["session"], mode="wifi", ip=HOST)
        client = self.http.station.device
        self.addCleanup(client.close)
        self.assertIsInstance(client, gateway.Gateway)
        self.receiver = client._client.sock.getsockname()
        self.assertEqual(self.receiver[0], HOST)
        self.assertIsNone(connected["identity"])
        session = connected["session"]
        for key in ("product_frame_hex", "measurement_frame_hex"):
            self.reader.sendto(bytes.fromhex(CAPTURE[key]), self.receiver)
        state = self.post("state")
        self.assertEqual((state["identity"], state["firmware"]), (CAPTURE["model"], CAPTURE["firmware"]))
        for reg, raw in CAPTURE["expected_raw_words"].items():
            if reg != "44453":
                self.assertEqual(state["samples"][reg][0], raw)
        for reg, before, after, width in CONTROLS:
            read = (reg, width)
            write = (reg, width, after)
            preview = self.post("preview", [read], session=session, reg=reg, before=before, after=after)
            confirm = dict(session=session, code=preview["code"], confirm=True)
            state = self.post("commit", [read, write, read], **confirm)
            self.assertEqual(state["samples"][str(reg)][0], after)
            self.assertEqual(state["journal"][0]["status"], "verified")
            self.assertEqual(self.post("commit", expected=409, **confirm)["error"], "expired")
            self.clock.sleep(3)
        self.assertEqual(self.writes, [(reg, new) for reg, _, new, _ in CONTROLS])
        journal = [json.loads(row) for row in (self.directory / "changes.jsonl").read_text().splitlines()]
        self.assertEqual([row["status"] for row in journal], ["pending", "verified"] * len(CONTROLS))
