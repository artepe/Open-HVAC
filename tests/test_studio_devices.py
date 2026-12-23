"""Studio live reads from Ouflex RPC and the Ouman USB consoles, against in-process fakes only."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.service_pro import studio
from tools.service_pro.studio import plan, poll

SERVICE = Path(studio.__file__).resolve().parent / "service"
sys.path.insert(0, str(SERVICE / "tests"))
import ouman_usb  # noqa: E402  (studio puts the service folder on sys.path)
from fake_ouflexc import FakeOuflexC  # noqa: E402


def usb(name, obj, prop=85, scale=1):
    return dict(id=name, function=3, address=0, format="u16", divisor=scale, source="ouflexc", object=obj, property=prop)


def eh(name, address=0, prop=None, scale=1):
    point = dict(id=name, function=3, address=address, format="u16", divisor=scale, source="eh800")
    if prop is not None:
        point["property"] = prop
    return point


class FakeEH800:
    def __init__(self, port):
        self.port = port

    def measurements(self):
        return [(45.5, "C"), (0.0, "C"), (-7.25, "C")]

    def get_property(self, prop):
        return dict(id=prop, name="L1_HUONEASETUSARVO", min=50, max=300, value=215)


class FakeRpc:
    calls = []

    def __init__(self, host, timeout=6):
        self.host = host

    def read(self, obj, prop, index=0xFFFFFFFF):
        FakeRpc.calls.append((self.host, obj, prop))
        if obj == 1:
            raise LookupError("property unavailable")
        return 8, 43.0


class DeviceTests(unittest.TestCase):
    def test_validation_opens_nothing(self):
        bad = [usb("a", 0), usb("a", 70000), dict(usb("a", 21), source="bacnet"), eh("a", 64),
               eh("a", prop=401), eh("a", prop=402), eh("a", prop=405), eh("a", prop=0),
               dict(id="a", function=3, address=0, format="u16", divisor=1, source="ouflex"),
               usb("a", 21, scale=0)]
        with patch("socket.create_connection") as connect, patch.object(ouman_usb.OuflexConsole, "open") as console:
            for point in bad:
                with self.assertRaises(ValueError, msg=point):
                    poll(dict(points=[usb("ok", 21), point]))
            with self.assertRaises(ValueError):  # Ouflex RPC still needs an address
                poll(dict(points=[dict(usb("r", 5), source="ouflex")]))
            connect.assert_not_called()
            console.assert_not_called()
        self.assertIsNone(plan(dict(points=[usb("a", 21), eh("b")]))["host"])

    def test_c203_s203_usb_values(self):
        dev = FakeOuflexC()
        dev.values.update({(21, 85): (8, -7.5), (21, 662): (29, 1), (459, 85): (8, 4.0)})
        opened = lambda device=None, write=False, log=None: ouman_usb.OuflexConsole(dev, write=write, gap=0)
        with patch.object(ouman_usb.OuflexConsole, "open", side_effect=opened):
            out = poll(dict(points=[usb("t", 21), usb("alarm", 21, 662), usb("set", 459, scale=2), usb("none", 99)]))
        self.assertEqual(out["values"], {"t": {"value": -7.5}, "alarm": {"value": 1}, "set": {"value": 2.0}})
        self.assertEqual(set(out["failures"]), {"none"})
        self.assertFalse(any(line.startswith(("SET", "DOWNLOAD", "UPLOAD", "FORMAT", "BOOT")) for line in dev.sent))

    def test_usb_missing_fails_every_point_without_crashing(self):
        out = poll(dict(points=[usb("t", 21), usb("u", 22)])) if not ouman_usb.usb_devices() else None
        if out is not None:
            self.assertEqual(set(out["failures"]), {"t", "u"})

    def test_eh800_measurements_and_parameters(self):
        with patch.object(ouman_usb, "usb_devices", return_value=[dict(device="/dev/cu.fake", kind="eh800")]), \
                patch("drivers.ouman.eh800.OumanUSB", FakeEH800):
            out = poll(dict(points=[eh("menovesi", 0), eh("ulko", 2), eh("asetus", prop=131, scale=10), eh("puuttuu", 9)]))
        self.assertEqual(out["values"]["menovesi"], {"value": 45.5})
        self.assertEqual(out["values"]["ulko"], {"value": -7.25})
        self.assertEqual(out["values"]["asetus"], {"value": 21.5})
        self.assertEqual(set(out["failures"]), {"puuttuu"})

    def test_ouflex_rpc_reads(self):
        FakeRpc.calls = []
        with patch("tools.outool.rpc.Client", FakeRpc):
            out = poll(dict(host="192.0.2.10", points=[
                dict(usb("curve", 9240594), source="ouflex"), dict(usb("gone", 1), source="ouflex")]))
        self.assertEqual(out["values"], {"curve": {"value": 43.0}})
        self.assertIn("gone", out["failures"])
        self.assertEqual(FakeRpc.calls, [("192.0.2.10", 9240594, 85), ("192.0.2.10", 1, 85)])


if __name__ == "__main__":
    unittest.main()
