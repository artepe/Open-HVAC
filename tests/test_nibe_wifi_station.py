"""NIBE Service Pro checks using only an in-memory pump and localhost HTTP."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nibe_wifi"))
import server
import station


class Pump:
    identity = "F1355-28"
    firmware = 9445

    def __init__(self, _ip):
        self.values = {47007: 6, 47011: 1, 47398: 210, 47041: 1, 40004: -21}
        self.samples, self.calls = {}, []
        self.failure = None

    def poll(self):
        pass

    def close(self):
        pass

    def read(self, reg, size):
        self.calls.append(("read", reg, size))
        if self.failure == "read":
            raise station.GatewayError("No reply")
        self.samples[reg] = self.values[reg], time.monotonic()
        return self.values[reg]

    def write(self, reg, raw, size):
        self.calls.append(("write", reg, raw, size))
        if self.failure == "write":
            raise station.GatewayError("Lost acknowledgement")
        if self.failure != "mismatch":
            self.values[reg] = raw
        if self.failure == "readback":
            self.failure = "read"
        return True


class ControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.log = self.directory / "changes.jsonl"
        self.app = station.Station(self.directory, factory=Pump)
        self.app.connect("wifi", "192.168.10.80")
        self.pump = self.app.device
        sleep = patch.object(station.time, "sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def send(self, path, **body):
        return self.app.dispatch(path, {"session": self.app.session, **body})

    def preview(self):
        return self.send("preview", reg=47011, before=1, after=-1)["code"]

    def audit(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_stale_samples_excluded_from_trend(self):
        self.pump.samples = {40004: (-21, time.monotonic() - station.STALE),
                             40071: (340, time.monotonic())}
        state = self.send("state")
        trend = dict(zip(state["columns"], state["trend"][-1][1:]))
        self.assertIsNone(trend[40004])
        self.assertEqual(trend[40071], 340)

    def test_simultaneous_confirmations_write_once(self):
        code = self.preview()
        gate = threading.Barrier(2)

        def confirm():
            gate.wait(timeout=2)
            try:
                self.send("commit", code=code, confirm=True)
            except station.Problem as exc:
                return str(exc)
            return "verified"

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(confirm) for _ in range(2)]
            self.assertCountEqual([job.result(timeout=3) for job in jobs], ["verified", "expired"])
        self.assertEqual([c[0] for c in self.pump.calls].count("write"), 1)

    def test_comfort_controls_and_readback(self):
        controls = [(47007, 6, 7, "s8"), (47011, 1, -1, "s8"),
                    (47398, 210, 215, "s16"), (47041, 1, 4, "s8")]
        profile = self.send("profile")
        self.assertEqual({reg for reg, point in profile.items() if point["edit"]},
                         {case[0] for case in controls})
        self.assertEqual(profile[47398]["factor"], 10)
        for reg, old, new, size in controls:
            with self.subTest(reg=reg):
                self.app.last_write = -float("inf")
                self.pump.calls.clear()
                ticket = self.send("preview", reg=reg, before=old, after=new)
                read = ("read", reg, size)
                self.assertEqual(self.pump.calls, [read])
                state = self.send("commit", code=ticket["code"], confirm=True)
                self.assertEqual(self.pump.calls, [read, read, ("write", reg, new, size), read])
                self.assertEqual(state["samples"][reg][0], new)
                self.assertFalse(state["blocked"])
                self.assertEqual(state["journal"][0]["actual"], new)
                pending, result = self.audit()[-2:]
                self.assertEqual([pending["status"], result["status"]], ["pending", "verified"])
                self.assertEqual((pending["reg"], pending["before"], pending["after"]), (reg, old, new))
                self.assertNotIn(ticket["code"], self.log.read_text())

    def test_invalid_controls_rejected_before_io(self):
        cases = [(40004, -21, -22), (47015, 200, 201), (99999, 1, 2), ("47011", 1, 2),
                 (47007, 6, 8), (47011, 1, 1), (47011, 10, 11), (47011, -11, -10),
                 (47011, 1, False), (47011, True, 2), (47011, 1, "2"), (47011, 1, None),
                 (47398, 210, 211.5), (47398, 210, 231), (47041, 1, 3)]
        for reg, old, new in cases:
            with self.subTest(reg=reg, old=old, new=new), self.assertRaises(station.Problem):
                self.send("preview", reg=reg, before=old, after=new)
        self.assertFalse(self.pump.calls)
        self.assertFalse(self.log.exists())

    def test_identity_current_value_and_preflight(self):
        self.pump.identity = None
        with self.assertRaisesRegex(station.Problem, "identity"):
            self.preview()
        self.assertFalse(self.pump.calls)
        self.pump.identity = "F1355-28"
        self.pump.values[47011] = -128
        with self.assertRaisesRegex(station.Problem, "invalid_current"):
            self.preview()
        self.pump.values[47011] = 2
        with self.assertRaisesRegex(station.Problem, "changed"):
            self.preview()
        self.pump.values[47011] = 1
        code = self.preview()
        self.pump.values[47011] = 2
        with self.assertRaisesRegex(station.Problem, "changed"):
            self.send("commit", code=code, confirm=True)
        self.pump.values[47011] = 1
        code = self.preview()
        self.pump.failure = "read"
        with self.assertRaises(station.GatewayError):
            self.send("commit", code=code, confirm=True)
        self.assertTrue(all(call[0] == "read" for call in self.pump.calls))
        self.assertFalse(self.log.exists())

    def test_requires_exact_confirmation_and_unexpired_single_use_code(self):
        for confirm in [False, 1, "true", None]:
            code = self.preview()
            with self.assertRaisesRegex(station.Problem, "expired"):
                self.send("commit", code=code, confirm=confirm)
            with self.assertRaisesRegex(station.Problem, "expired"):
                self.send("commit", code=code, confirm=True)
        code = self.preview()
        self.app.ticket["deadline"] = 0
        with self.assertRaisesRegex(station.Problem, "expired"):
            self.send("commit", code=code, confirm=True)
        first = self.preview()
        self.preview()
        with self.assertRaisesRegex(station.Problem, "expired"):
            self.send("commit", code=first, confirm=True)
        self.assertTrue(all(call[0] == "read" for call in self.pump.calls))

    def test_timeout_during_preflight(self):
        code = self.preview()
        ticket = self.app.ticket
        original = self.pump.read

        def slow_read(*args):
            ticket["deadline"] = 0
            return original(*args)

        self.pump.read = slow_read
        with self.assertRaisesRegex(station.Problem, "expired"):
            self.send("commit", code=code, confirm=True)
        self.assertFalse(self.log.exists())

    def test_cross_session_and_demo_isolation(self):
        wifi_session = self.app.session
        code = self.preview()
        self.send("connect", mode="demo")
        for session in [wifi_session, self.app.session]:
            with self.assertRaisesRegex(station.Problem, "expired"):
                self.send("commit", session=session, code=code, confirm=True)
        self.send("commit", code=self.preview(), confirm=True)
        self.assertEqual(self.app.device.values[47011], -1)
        self.assertEqual(self.pump.values[47011], 1)
        self.assertFalse(self.log.exists())
        state = self.send("connect", mode="wifi", ip="192.168.10.81")
        self.assertFalse(state["samples"])
        self.assertFalse(state["journal"])
        self.assertTrue(all(v is None for row in state["trend"] for v in row[1:]))

    def test_no_replay_or_rapid_second_write(self):
        code = self.preview()
        self.send("commit", code=code, confirm=True)
        with self.assertRaisesRegex(station.Problem, "expired"):
            self.send("commit", code=code, confirm=True)
        undo = self.send("preview", reg=47011, before=-1, after=1)
        with self.assertRaisesRegex(station.Problem, "rate"):
            self.send("commit", code=undo["code"], confirm=True)
        self.assertEqual([c[0] for c in self.pump.calls].count("write"), 1)

    def failed_write(self, error, status):
        self.pump.failure = error
        with self.assertRaisesRegex(station.Problem, status):
            self.send("commit", code=self.preview(), confirm=True)
        self.assertTrue(self.send("state")["blocked"])
        with self.assertRaisesRegex(station.Problem, "blocked"):
            self.preview()
        self.assertEqual([c[0] for c in self.pump.calls].count("write"), 1)
        self.assertEqual([item["status"] for item in self.audit()], ["pending", status])

    def test_missing_acknowledgement(self):
        self.failed_write("write", "uncertain")

    def test_failed_readback(self):
        self.failed_write("readback", "uncertain")

    def test_mismatched_readback(self):
        self.failed_write("mismatch", "mismatch")
        self.assertEqual(self.audit()[-1]["actual"], 1)

    def test_audit_failure_before_write(self):
        with patch.object(station.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(station.Problem, "log"):
                self.send("commit", code=self.preview(), confirm=True)
        self.assertTrue(all(call[0] == "read" for call in self.pump.calls))

    def test_audit_failure_after_write_blocks_more_changes(self):
        with patch.object(station.os, "fsync", side_effect=[None, OSError("disk full")]):
            with self.assertRaisesRegex(station.Problem, "log_after"):
                self.send("commit", code=self.preview(), confirm=True)
        self.assertEqual([c[0] for c in self.pump.calls].count("write"), 1)
        self.assertTrue(self.send("state")["blocked"])


class HttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.http = server.make_server(station.Station(Path(temp.name), factory=Pump))
        self.assertEqual(self.http.server_address[0], "127.0.0.1")
        self.addCleanup(self.http.server_close)
        worker = threading.Thread(target=self.http.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.http.shutdown)
        self.headers = {"Origin": "http://" + self.http.host, "Host": self.http.host,
                        "X-Session": self.http.key, "Content-Type": "application/json"}

    def post(self, path="/api/state", body=b"{}", **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        connection = http.client.HTTPConnection(*self.http.server_address, timeout=2)
        try:
            connection.request("POST", path, body=body, headers={**self.headers, **headers})
            response = connection.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_local_ui_does_not_expose_capability_or_arbitrary_files(self):
        for path, host, expected in [("/", self.http.host, 200), ("/", "other.invalid", 404),
                                     ("/station.py", self.http.host, 404)]:
            connection = http.client.HTTPConnection(*self.http.server_address, timeout=2)
            try:
                connection.request("GET", path, headers={"Host": host})
                response = connection.getresponse()
                self.assertEqual(response.status, expected)
                self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
                self.assertNotIn(self.http.key.encode(), response.read())
            finally:
                connection.close()

    def test_host_origin_key_and_content_type(self):
        for field, value in [("Origin", "null"), ("Origin", "https://" + self.http.host),
                             ("Host", "other.invalid"), ("X-Session", ""), ("X-Session", "wrong"),
                             ("Content-Type", "text/plain")]:
            with self.subTest(field=field):
                self.assertEqual(self.post(**{field: value}), (403, {"error": "denied"}))
        self.headers.pop("Origin")
        self.assertEqual(self.post()[0], 403)

    def test_malformed_requests(self):
        for payload in [b"{}", b"[]", b"!", b" " * 2048 + b"{}"]:
            with self.subTest(length=len(payload)):
                path = "/non-api" if payload == b"{}" else "/api/state"
                self.assertEqual(self.post(path, payload)[0], 400)
        self.assertEqual(self.post("/api/read", {"reg": 47011}), (409, {"error": "expired"}))

    def test_http_control_flow_and_replay(self):
        status, state = self.post()
        self.assertEqual((status, state["mode"]), (200, "demo"))
        session = state["session"]
        status, ticket = self.post("/api/preview", dict(session=session, reg=47007, before=6, after=7))
        self.assertEqual(status, 200)
        confirm = dict(session=session, code=ticket["code"], confirm=True)
        status, state = self.post("/api/commit", confirm)
        self.assertEqual((status, state["samples"]["47007"][0]), (200, 7))
        self.assertEqual(self.post("/api/commit", confirm), (409, {"error": "expired"}))
