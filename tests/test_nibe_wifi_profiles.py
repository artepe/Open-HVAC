"""S1255 session boundaries and control checks, no network."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/nibe_wifi"))
import station


class Profiles(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "changes.jsonl"
        self.app = station.Station(self.log.parent)
        self.pump = station.SDemo()
        driver = patch.object(station.s1255, "S1255", return_value=self.pump)
        self.driver = driver.start()
        self.addCleanup(driver.stop)

    def send(self, path, **body):
        return self.app.dispatch(path, {"session": self.app.session, **body})

    def connect(self, **args):
        return self.send("connect", mode="s1255", ip="192.168.10.8", unit=3, **args)

    def test_select_and_isolate_simulators(self):
        for mode, ids in [("sdemo", (26, 30, 56)), ("demo", station.EDITABLE)]:
            s = self.send("connect", mode=mode)
            self.assertEqual(sorted(r for r, p in s["profile"].items() if p["edit"]), sorted(ids))
            self.assertTrue(set(s["samples"]) <= s["profile"].keys())
            self.assertTrue(s["can_write"])
            if mode == "sdemo":
                self.assertEqual(len(s["profile"]), 28)
                for r in (34, 38, 40, 96, 853, 2014, 2196):
                    self.assertFalse(s["profile"][r]["edit"])
                    self.assertIn(r, s["samples"])
                ticket = self.send("preview", reg=30, before=1, after=0)
                s = self.send("commit", code=ticket["code"], confirm=True)
                self.assertEqual(s["samples"][30][0], 0)
        self.assertNotIn(30, s["samples"])
        self.assertFalse(s["journal"])
        self.assertFalse(self.log.exists())
        self.driver.assert_not_called()

    def test_read_only_default_no_background_io(self):
        with patch.object(self.pump, "read", wraps=self.pump.read) as read:
            s = self.connect()
            self.assertFalse(s["can_write"])
            self.driver.assert_called_once_with("192.168.10.8", 3)
            self.assertEqual(read.call_count, 5)
            self.send("state")
            self.assertEqual(read.call_count, 5)
            self.send("update")
            self.assertEqual(read.call_count, 13)
            with self.assertRaisesRegex(station.Problem, "readonly"):
                self.send("preview", reg=30, before=1, after=0)
            self.assertEqual(read.call_count, 13)
            with self.assertRaisesRegex(station.Problem, "configuration"):
                self.connect(allow_changes="true")

    def test_preflight_separation_and_controls(self):
        self.connect(allow_changes=True)
        for reg, before, after in [(47007, 6, 7), (26, 6, 8), (30, 0, -2), (56, 1, 3)]:
            with self.assertRaises(station.Problem):
                self.send("preview", reg=reg, before=before, after=after)
        for reg, old, target in [(26, 6, 7), (30, 1, 0), (56, 1, 4)]:
            ticket = self.send("preview", reg=reg, before=old, after=target)
            self.app.last_write = -float("inf")
            with patch.object(station.time, "sleep"):
                state = self.send("commit", code=ticket["code"], confirm=True)
            self.assertEqual(state["samples"][reg][0], target)
            self.assertEqual(state["journal"][0]["status"], "verified")
        events = [json.loads(row) for row in self.log.read_text().splitlines()]
        self.assertEqual([e["status"] for e in events], ["pending", "verified"] * 3)
        self.assertTrue(all(e["unit"] == 3 and e["model"] == "S1255" for e in events))

    def test_lost_connection_cancels_permission(self):
        self.connect(allow_changes=True)
        ticket = self.send("preview", reg=30, before=1, after=0)
        with patch.object(self.pump, "read", side_effect=station.GatewayError("connection lost")):
            with self.assertRaises(station.GatewayError):
                self.send("read", reg=1)
        self.assertFalse(self.send("state")["can_write"])
        with self.assertRaisesRegex(station.Problem, "expired"):
            self.send("commit", code=ticket["code"], confirm=True)
        self.assertFalse(self.log.exists())
