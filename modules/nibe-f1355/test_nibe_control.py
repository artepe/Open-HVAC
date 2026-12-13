import argparse
import socket
import threading
import unittest

import nibe_write
from nibegw import (Denied, NibeGW, Uncertain, checksum, decode_value, encode_value, parse_responses,
                    read_request, write_request)


class Framing(unittest.TestCase):
    # Vectors published in the upstream NibeGW test-suite (protocol facts, not copied code).
    def test_read_requests(self):
        self.assertEqual(read_request(43424).hex(), "c06902a0a9a2")
        self.assertEqual(read_request(43086).hex(), "c069024ea84d")

    def test_write_request(self):
        self.assertEqual(write_request(48132, 4, "s8").hex(), "c06b0604bc0400000011")

    def test_negative_values_are_zero_padded(self):
        self.assertEqual(encode_value(-2, "s8"), b"\xfe\0\0\0")
        self.assertEqual(encode_value(-100, "s16"), b"\x9c\xff\0\0")
        self.assertEqual(decode_value(b"\xfe\0\0\0", "s8"), -2)

    def test_32_bit_writes_refused(self):
        with self.assertRaises(ValueError):
            write_request(40940, -100, "s32")

    def test_checksum_5c_is_sent_as_c5(self):
        self.assertEqual(checksum(b"\x5c"), 0xC5)

    def test_responses(self):
        self.assertEqual(parse_responses(bytes.fromhex("5c00206a06a0a9f5120000a2")),
                         [(0x6A, bytes.fromhex("a0a9f5120000"))])
        self.assertEqual(parse_responses(bytes.fromhex("065c00206c01014c")), [(0x6C, b"\x01")])
        with self.assertRaises(ValueError):
            parse_responses(bytes.fromhex("5c00206c010142"))


class FakePump:
    def __init__(self, values, deny=False, silent=False, drift=None):
        self.values, self.deny, self.silent, self.drift, self.writes = dict(values), deny, silent, drift, []

    def read(self, register, size):
        if self.drift and self.drift[0] == len(self.writes) and register in self.values:
            self.values[register] = self.drift[1]
            self.drift = None
        return self.values[register]

    def write(self, register, raw, size):
        self.writes.append((register, raw))
        if self.silent:
            raise Uncertain("no answer")
        if self.deny:
            raise Denied("denied")
        self.values[register] = raw


def args(**kw):
    base = dict(register=47011, value=-1.0, expect=0.0, site_min=None, site_max=None, apply=False,
                audit=None, settle=0)
    base.update(kw)
    return argparse.Namespace(**base)


class Control(unittest.TestCase):
    def go(self, pump, confirm="APPLY", **kw):
        return nibe_write.run(args(**kw), pump, confirm=lambda _: confirm, out=lambda *_: None)

    def test_preview_writes_nothing(self):
        pump = FakePump({47011: 0})
        self.assertEqual(self.go(pump), 0)
        self.assertEqual(pump.writes, [])

    def test_apply_and_readback(self):
        pump = FakePump({47011: 0})
        self.assertEqual(self.go(pump, apply=True), 0)
        self.assertEqual(pump.values[47011], -1)

    def test_scaled_register(self):
        pump = FakePump({47398: 200})
        self.assertEqual(self.go(pump, register=47398, expect=20.0, value=21.5, apply=True), 0)
        self.assertEqual(pump.writes, [(47398, 215)])

    def test_refusals(self):
        cases = [
            dict(register=47011, expect=1.0),                       # display value differs
            dict(register=47011, value=-3.0),                       # step > 2
            dict(register=47041, expect=1.0, value=3.0),            # 3 is not an allowed comfort mode
            dict(register=47398, expect=20.0, value=21.55),         # finer than resolution
            dict(register=40004, expect=0.0, value=1.0),            # not allowlisted
            dict(register=47398, expect=20.0, value=21.0, site_max=20.5),
        ]
        for case in cases:
            pump = FakePump({47011: 0, 47041: 1, 47398: 200, 40004: 0})
            with self.subTest(case), self.assertRaises(nibe_write.Refused):
                self.go(pump, apply=True, **case)
            self.assertEqual(pump.writes, [])

    def test_not_confirmed(self):
        pump = FakePump({47011: 0})
        with self.assertRaises(nibe_write.Refused):
            self.go(pump, apply=True, confirm="yes")
        self.assertEqual(pump.writes, [])

    def test_value_changed_during_confirmation(self):
        pump = FakePump({47011: 0})
        calls = []

        def read(register, size):
            calls.append(register)
            return 0 if len(calls) == 1 else 1
        pump.read = read
        with self.assertRaises(nibe_write.Refused):
            self.go(pump, apply=True)
        self.assertEqual(pump.writes, [])

    def test_uncertain_and_denied_are_not_retried(self):
        for pump, error in ((FakePump({47011: 0}, silent=True), Uncertain), (FakePump({47011: 0}, deny=True), Denied)):
            with self.assertRaises(error):
                self.go(pump, apply=True)
            self.assertEqual(len(pump.writes), 1)

    def test_readback_mismatch(self):
        pump = FakePump({47011: 0})
        pump.write = lambda register, raw, size: pump.writes.append((register, raw))
        self.assertEqual(self.go(pump, apply=True), 5)


class UdpRoundTrip(unittest.TestCase):
    def test_client_over_loopback(self):
        gw = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        gw.bind(("127.0.0.1", 0))
        port = gw.getsockname()[1]
        client = NibeGW("127.0.0.1", read_port=port, write_port=port, listen=("127.0.0.1", 0), timeout=2)
        reply_to = client.sock.getsockname()

        def gateway():
            for _ in range(2):
                data, _ = gw.recvfrom(64)
                if data[1] == 0x69:
                    gw.sendto(bytes.fromhex("5c00206a06a0a9f5120000a2"), reply_to)
                else:
                    gw.sendto(bytes.fromhex("5c00206c01014c"), reply_to)
        thread = threading.Thread(target=gateway)
        thread.start()
        try:
            self.assertEqual(client.read(43424, "s32"), 4853)
            self.assertTrue(client.write(48132, 4, "s8"))
        finally:
            thread.join(3)
            client.close()
            gw.close()


if __name__ == "__main__":
    unittest.main()
