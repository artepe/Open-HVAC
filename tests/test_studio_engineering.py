"""Profile conversion and multi-word reads over an isolated local fixture."""
import threading
import unittest
from unittest.mock import patch
from tools.ouflex_simulator import Server
from tools.service_pro.catalog import library
from tools.service_pro.studio import poll


def request(points, port=502):
    return dict(host="127.0.0.1", port=port, unit=1, points=points)


def point(fmt="i32", offset=1, fc=3):
    return dict(id=fmt, function=fc, address=offset, format=fmt, divisor=10)


class Engineering(unittest.TestCase):
    def test_multiword_loopback(self):
        with Server(("127.0.0.1", 0)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                points = [point(), point("u32"), point("i16", 2)]
                result = poll(request(points, server.server_address[1]))
                values = result["values"]
                self.assertEqual(result["failures"], {})
                self.assertEqual(values["i32"]["value"], -12.3)
                self.assertEqual(values["i16"]["value"], -12.3)
                self.assertEqual(values["u32"]["value"], (2**32-123)/10)
                self.assertEqual(server.model.requests, [bytes.fromhex("0300010002"), bytes.fromhex("0300020001")])
                self.assertIn("i32", poll(request([point(offset=4)],server.server_address[1]))["failures"])
            finally:
                server.shutdown()
                thread.join()

    def test_invalid_span_and_type(self):
        with patch("socket.create_connection") as connect:
            for bad in [point(offset=65535), point(fc=1), point(fc=2), point(fc=6), point("i64")]:
                with self.assertRaises(ValueError):
                    poll(request([bad]))
            connect.assert_not_called()

    def test_profiles(self):
        everything = library()
        rows = [r for r in everything if "source" not in r["mapping"]]  # Modbus profiles
        self.assertEqual(len(rows),42)
        self.assertEqual(len({(r["profile"],r["mapping"]["address"]) for r in rows}),42)
        self.assertTrue(all(r["mapping"]["function"] == 3 for r in rows))
        usb = [r for r in everything if r["mapping"].get("source") == "eh800"]
        self.assertEqual(len(usb), 56)  # EH-800 and EH-800B, 28 MEASUREMENTS rows each
        self.assertEqual(len(everything), 42 + 56)
        self.assertEqual({r["profile"] for r in usb}, {"EH-800 · USB", "EH-800B · USB"})
        self.assertEqual(sorted(r["mapping"]["address"] for r in usb if r["profile"] == "EH-800B · USB"), list(range(28)))
        supply = next(r for r in rows if r["profile"] == "C203 · 3.0.10" and r["key"] == "l1_supply")
        self.assertEqual(supply["mapping"],dict(address=201,function=3,format="i16",divisor=10))
