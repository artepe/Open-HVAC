"""S1255 TCP integration checks on an ephemeral loopback listener only."""
from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Network
from pathlib import Path
import select
import socket
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nibe_wifi"))
import s1255
from gateway import GatewayError

LOCAL = "127.0.0.1"


class ConfigurationTests(unittest.TestCase):
    def test_address_unit_and_lazy_constructor(self):
        with patch("socket.socket") as make_socket:
            for ip in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "224.1.1.1", "8.8.8.8",
                       "169.254.1.1", "172.32.0.1", "192.168.10.255", "10.1.2.0"):
                with self.subTest(ip=ip), self.assertRaises(GatewayError):
                    s1255.S1255(ip)
            for unit in (0, 248, "1", True, None, 1.0):
                with self.subTest(unit=unit), self.assertRaises(GatewayError):
                    s1255.S1255("192.168.1.2", unit)
            for ip in ("192.168.1.2", "10.1.2.3", "172.31.0.1"):
                client = s1255.S1255(ip)
                self.assertEqual((client.ip, client.unit, client.identity), (ip, 1, "S1255"))
                self.assertIsNone(client.firmware)
                client.poll()
                client.close()
                with self.assertRaises(GatewayError):
                    client.read(1, "s16")
            make_socket.assert_not_called()
        self.assertEqual(s1255._PORT, 502)

    def test_invalid_requests_never_touch_the_socket(self):
        pump = s1255.S1255("192.168.1.2")
        with patch("socket.socket") as make_socket:
            for reg, size in [(40004, "s16"), (1, "u16"), (True, "s16")]:
                with self.subTest(reg=reg), self.assertRaises(GatewayError):
                    pump.read(reg, size)
            for reg, raw, size in [(1, 3, "s16"), (18, 0, "s16"), (26, -1, "s8"), (26, 16, "s8"),
                                   (30, -11, "s8"), (30, 11, "s8"), (30, 1, "s16"),
                                   (30, True, "s8"), (30, 2.0, "s8"), (56, 3, "s8")]:
                with self.subTest(reg=reg, raw=raw), self.assertRaises(GatewayError):
                    pump.write(reg, raw, size)
            make_socket.assert_not_called()
        self.assertEqual([s1255.POINTS[r]["max_step_raw"] for r in (26, 30)], [1, 1])


class ModbusLoopbackTests(unittest.TestCase):
    def setUp(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(self.listener.close)
        self.listener.bind((LOCAL, 0))
        self.listener.listen()
        self.listener.settimeout(2)
        for key, value in [("_NETWORKS", (IPv4Network(LOCAL + "/32"),)),
                           ("_PORT", self.listener.getsockname()[1])]:
            change = patch.object(s1255, key, value)
            change.start()
            self.addCleanup(change.stop)
        self.pump = s1255.S1255(LOCAL, unit=247)
        self.addCleanup(self.pump.close)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(self.worker.shutdown)
        self.peer = None
        self.tx = 0

    def request(self, fc, reg, field=1):
        """Act as the server. Validate the complete MBAP header and request PDU."""
        size = s1255.POINTS[reg]["size"]
        if fc == 6:
            result = self.worker.submit(self.pump.write, reg, field, size)
        else:
            result = self.worker.submit(self.pump.read, reg, size)
        if self.peer is None:
            self.peer, address = self.listener.accept()
            self.addCleanup(self.peer.close)
            self.peer.settimeout(2)
            self.assertEqual(address[0], LOCAL)
        self.tx += 1
        data = bytearray()
        while len(data) < 12:
            part = self.peer.recv(12 - len(data))
            self.assertTrue(part)
            data.extend(part)
        self.assertEqual(data, struct.pack(">HHHBBHH", self.tx, 0, 6, 247, fc, reg, field & 65535))
        return result

    def reply(self, pdu, *, tx=None, protocol=0, unit=247, length=None):
        header = struct.pack(">HHHB", self.tx if tx is None else tx, protocol,
                             len(pdu) + 1 if length is None else length, unit)
        self.peer.sendall(header[:4])
        self.peer.sendall(header[4:] + pdu)

    def failed(self, result):
        with self.assertRaises(GatewayError):
            result.result(timeout=3)
        # A bad MBAP header closes the connection with unread bytes, which
        # can present as a reset rather than EOF on the simulator side.
        try:
            self.assertEqual(self.peer.recv(1), b"")
        except ConnectionResetError:
            pass
        self.assertFalse(select.select([self.listener], [], [], 0)[0], "unexpected reconnect")
        self.peer.close()
        self.peer = None

    def test_all_measurements_and_scaling_metadata(self):
        temperatures = (1, 5, 7, 8, 9, 10, 11, 12, 13, 14, 16, 39, 86)
        rows = [(reg, 4, -123, 10) for reg in temperatures]
        rows += [(1046, 4, 516, 10), (1100, 4, 1, 1), (1102, 4, 52, 1), (1104, 4, 100, 1),
                 (18, 3, -3210, 10)]
        for reg, fc, raw, factor in rows:
            self.assertEqual(s1255.POINTS[reg]["factor"], factor)
            result = self.request(fc, reg)
            self.reply(struct.pack(">BBH", fc, 2, raw & 65535))
            self.assertEqual(result.result(timeout=2), raw)
            self.assertEqual(self.pump.samples[reg][0], raw)

    def test_control_reads_and_exact_single_write_echo(self):
        for reg, before, after in [(26, 6, 7), (30, 0, -1), (56, 1, 4)]:
            read = self.request(3, reg)
            self.reply(struct.pack(">BBH", 3, 2, before))
            self.assertEqual(read.result(timeout=2), before)
            write = self.request(6, reg, after)
            self.reply(struct.pack(">BHh", 6, reg, after))
            self.assertIs(write.result(timeout=2), True)
            self.assertNotIn(reg, self.pump.samples)
            read = self.request(3, reg)
            self.reply(struct.pack(">BBh", 3, 2, after))
            self.assertEqual(read.result(timeout=2), after)
        read = self.request(3, 30)
        self.reply(b"\x03\x02\x00\xff")
        self.assertEqual(read.result(timeout=2), -1)

    def test_missing_values_never_refresh_a_sample(self):
        for reg, fc, word in [(1, 4, 0x8000), (1046, 4, 0xFFFF), (1100, 4, 2),
                              (1102, 4, 0x00FF), (30, 3, 0x0080), (30, 3, 0xFF80),
                              (30, 3, 0x0102)]:
            self.pump.samples[reg] = (1, 1.0)
            result = self.request(fc, reg)
            self.reply(struct.pack(">BBH", fc, 2, word))
            with self.assertRaises(GatewayError):
                result.result(timeout=2)
            self.assertNotIn(reg, self.pump.samples)

    def test_malformed_headers_wrong_function_and_exceptions(self):
        good = b"\x04\x02\x00\x01"
        for pdu, changes in [(good, dict(tx=250)), (good, dict(protocol=1)), (good, dict(unit=1)),
                             (good, dict(length=255)), (b"\x03\x02\x00\x01", {}),
                             (b"\x04\x01\x00\x01", {}), (b"\x84\x02", {})]:
            result = self.request(4, 1)
            self.reply(pdu, **changes)
            self.failed(result)

    def test_wrong_echo_exception_and_truncated_reply_never_retried(self):
        for pdu in [b"\x06\x00\x1a\xff\xff", b"\x06\x00\x1e\x00\xff", b"\x86\x03"]:
            result = self.request(6, 30, -1)
            self.reply(pdu)
            self.failed(result)
        result = self.request(6, 26, 7)
        self.peer.sendall(b"\x00")
        self.peer.shutdown(socket.SHUT_WR)
        self.failed(result)

    def test_write_timeout_never_retried(self):
        with patch.object(s1255, "_TIMEOUT", .2):
            self.failed(self.request(6, 26, 7))
