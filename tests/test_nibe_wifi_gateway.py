"""Wi-Fi gateway tests with a historical capture and an in-memory UDP socket."""
from collections import deque
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nibe_wifi"))
import gateway  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures/nibe_f1355_passive_capture.json").read_text())
PRODUCT = bytes.fromhex(FIXTURE["product_frame_hex"])
LOG = bytes.fromhex(FIXTURE["measurement_frame_hex"])
HOST = "192.168.10.80"


def frame(command, data, address=0x20):
    data = data.replace(b"\\", b"\\\\")
    body = bytes([0, address, command, len(data)]) + data
    return b"\x5c" + body + bytes([gateway.nibegw.checksum(body)])


def word(number):
    return number.to_bytes(2, "little")


class FakeUDP:
    def __init__(self):
        self.queue = deque()
        self.replies = []
        self.sent = []
        self.closed = False

    def bind(self, addr):
        self.bound = addr

    def close(self):
        self.closed = True

    def setblocking(self, flag):
        self.blocking = flag

    def settimeout(self, timeout):
        self.blocking = timeout > 0

    def sendto(self, request, dest):
        self.sent.append((request, dest))
        self.queue.extend((reply, (HOST, 9999)) for reply in self.replies)
        self.replies.clear()
        return len(request)

    def recvfrom(self, limit):
        if self.queue:
            return self.queue.popleft()
        if self.blocking:
            raise socket.timeout()
        raise BlockingIOError()


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.sock = FakeUDP()
        patcher = patch("socket.socket", return_value=self.sock)
        self.make_socket = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = gateway.Gateway(HOST)
        self.addCleanup(self.client.close)

    def queue(self, *frames, host=HOST):
        self.sock.queue.append((b"".join(frames), (host, 9999)))

    def test_only_local_gateway_addresses(self):
        for addr in ["localhost", "127.0.0.1", "224.1.1.1", "172.32.0.9", "8.8.8.8",
                     "192.168.1.255", "0.0.0.0", "169.254.1.5", "::1", None, 123]:
            with self.subTest(addr=addr), self.assertRaises(gateway.GatewayError):
                gateway.Gateway(addr)
        self.make_socket.assert_called_once()
        self.assertEqual(self.sock.bound, ("0.0.0.0", 9999))

    def test_historical_capture(self):
        self.queue(LOG, PRODUCT)
        self.client.poll()
        self.assertEqual(self.client.identity, FIXTURE["model"])
        self.assertEqual(self.client.firmware, FIXTURE["firmware"])
        self.assertEqual({reg: sample[0] for reg, sample in self.client.samples.items()},
                         {int(r): v for r, v in FIXTURE["expected_raw_words"].items() if r != "44453"})
        self.assertFalse(self.sock.sent)

    def test_no_id_no_traffic(self):
        self.queue(LOG)
        self.queue(PRODUCT, host="10.0.0.1")
        self.queue(PRODUCT[:-1] + b"\x00")
        self.queue(frame(0x6D, b"\x01\x24\xe5F1355-28", 0x21))
        with self.assertRaises(gateway.GatewayError):
            self.client.write(47011, 1, "s8")
        with self.assertRaises(gateway.GatewayError):
            self.client.read(47011, "s8")
        self.assertIsNone(self.client.identity)
        self.assertFalse(self.client.samples)
        self.assertFalse(self.sock.sent)

    def test_sticky_model_mismatch_even_after_valid_reply(self):
        self.queue(PRODUCT, LOG)
        self.sock.replies = [frame(0x6A, word(47011) + bytes(4)) +
                             frame(0x6D, b"\x01\x24\xe5F1345") + PRODUCT]
        with self.assertRaises(gateway.GatewayError):
            self.client.read(47011, "s8")
        self.queue(PRODUCT)
        with self.assertRaises(gateway.GatewayError):
            self.client.write(47011, 1, "s8")
        self.assertIsNone(self.client.identity)
        self.assertFalse(self.client.samples)
        self.assertEqual(len(self.sock.sent), 1)

    def test_read_validates_address_and_preserves_live_samples(self):
        reg = word(47011)
        self.queue(PRODUCT, frame(0x6A, reg + bytes(4)))  # stale
        self.sock.replies = [LOG, frame(0x6A, reg + bytes(4), 0x21),
                             frame(0x6A, word(47007) + bytes(4)), frame(0x6A, reg),
                             frame(0x6A, reg + b"\xfe\0\0\0")]
        self.assertEqual(self.client.read(47011, "s8"), -2)
        self.assertEqual(self.client.samples[47011][0], -2)
        self.assertEqual(self.client.samples[40004][0], 31)
        self.assertEqual(self.sock.sent, [(gateway.nibegw.read_request(47011), (HOST, 9999))])

    def test_unavailable_values_removed(self):
        self.queue(PRODUCT, LOG)
        self.sock.replies = [frame(0x6A, word(40004) + word(0x8000) + word(0))]
        with self.assertRaises(gateway.GatewayError):
            self.client.read(40004, "s16")
        self.assertNotIn(40004, self.client.samples)
        self.queue(frame(0x68, word(43434) + word(2) + word(43436) + word(255)))
        self.client.poll()
        self.assertNotIn(43434, self.client.samples)
        self.assertNotIn(43436, self.client.samples)

    def test_log_words_in_one_packet(self):
        self.queue(PRODUCT, frame(0x68, word(43414) + word(42)))
        self.queue(frame(0x68, word(43415) + word(2)))
        self.queue(frame(0x68, word(40004) + word(2) + word(40004) + word(3)))
        self.client.poll()
        self.assertFalse(self.client.samples)
        self.queue(frame(0x68, word(43415) + word(2) + word(43414) + word(0x5C)))
        self.client.poll()
        self.assertEqual(self.client.samples[43414][0], 0x2005C)

    def test_write_once_no_assumed_sample(self):
        self.queue(PRODUCT)
        self.sock.replies = [LOG, frame(0x6C, b"\x01")]
        self.assertTrue(self.client.write(48132, 4, "s8"))
        self.assertNotIn(48132, self.client.samples)
        self.assertEqual(self.sock.sent, [(bytes.fromhex("c06b0604bc0400000011"), (HOST, 10000))])

    def test_timeout_and_denial_do_not_retry(self):
        self.queue(PRODUCT, frame(0x6C, b"\x01"))  # no new reply
        with self.assertRaisesRegex(gateway.GatewayError, "No matching"):
            self.client.write(47011, 1, "s8")
        self.assertEqual(len(self.sock.sent), 1)
        self.sock.replies = [frame(0x6C, b"\x00")]
        with self.assertRaisesRegex(gateway.GatewayError, "rejected"):
            self.client.write(47011, 1, "s8")
        self.assertEqual(len(self.sock.sent), 2)

    def test_invalid_requests_never_sent(self):
        self.queue(PRODUCT)
        for args in [(40004, 1, "s16"), (47011, 1, "u8"), (47041, 3, "s8"),
                     (47011, -11, "s8"), (47011, True, "s8"), (47011, 1.5, "s8")]:
            with self.subTest(args=args), self.assertRaises(gateway.GatewayError):
                self.client.write(*args)
        with self.assertRaises(gateway.GatewayError):
            self.client.read(47011, "s16")
        self.assertFalse(self.sock.sent)

    def test_queue_limit_blocks_request(self):
        self.queue(PRODUCT)
        for _ in range(70):
            self.queue(LOG)
        with self.assertRaisesRegex(gateway.GatewayError, "busy"):
            self.client.write(47011, 1, "s8")
        self.assertTrue(self.sock.queue)
        self.assertFalse(self.sock.sent)
