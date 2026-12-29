"""Simulate a private peer over loopback, without exposing a network listener."""
import http.client
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nibe_wifi"))
import server
import mobile

LOCAL = "127.0.0.1"


class Sharing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s = server.Station(Path(tmp.name))
        self.s.connect("sdemo")
        self.mac = server.make_server(self.s)
        self.addCleanup(self.mac.server_close)
        self.m = self.mac.mobile
        self.addCleanup(self.m.stop)
        for mock in (patch.object(mobile, "devices", return_value=(LOCAL, {LOCAL:"Test"})),
                     patch.object(mobile, "qr", return_value="demo")):
            mock.start()
            self.addCleanup(mock.stop)

    def send(self, path, **body):
        return self.m.dispatch(self.mac, path, dict(session=self.s.session, **body))

    def post(self, path, key=None, **body):
        h = self.m.active
        c = http.client.HTTPConnection(h.host, timeout=3)
        self.addCleanup(c.close)
        c.request("POST", "/api/" + path, json.dumps(dict(session=self.s.session, **body)),
                  {"Origin":"http://" + h.host, "Content-Type":"application/json",
                   "X-Session":key or h.key})
        return json.load(c.getresponse())

    def test_isolation(self):
        self.send("share", phone=LOCAL)
        h = self.m.active
        self.assertFalse(h.verify_request(Mock(), ("100.65.0.1", 5090)))
        self.assertFalse(self.post("state")["can_write"])
        self.assertEqual(self.post("state", key=self.mac.key)["error"], "denied")
        for path in ("connect", "share", "stop", "phones"):
            self.assertEqual(self.post(path)["error"], "denied")
        for path in ("preview", "commit"):
            self.assertEqual(self.post(path)["error"], "readonly")
        h.deadline = 0
        self.assertEqual(self.post("state")["error"], "denied")
        self.send("stop")
        self.assertIsNone(self.m.active)

    def test_confirm_then_revoke(self):
        self.send("share", phone=LOCAL, write=True)
        a = self.post("preview", reg=30, before=1, after=2)
        r = self.post("commit", code=a["code"], confirm=True)
        self.assertEqual(r["samples"]["30"][0], 2)
        self.assertEqual(self.post("commit", code=a["code"], confirm=True)["error"], "expired")
        self.send("connect", mode="demo")
        self.assertIsNone(self.m.active)

    def test_route_is_local_only(self):
        with patch.object(mobile.subprocess, "check_output", return_value="  interface: utun8\n"):
            self.assertTrue(self.send("route", ip="192.168.10.8")["tunnel"])
            self.send("share", phone=LOCAL)
            self.assertEqual(self.post("route", ip="192.168.10.8")["error"], "denied")
