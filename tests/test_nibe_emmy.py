"""NIBE EMMY COM session and Service Pro backend against a fake console on a pty."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "service_pro" / "nibe"))
import emmy_session as es  # noqa: E402
import nibe_emmy  # noqa: E402
import nibe_map  # noqa: E402

READ = {"b", "RV", "QR", "AI", "RI", "RL", "WI"}
IOREG = """+-o NIBE EMMY COM@00100000  <class IOUSBHostDevice, id 0x1000456e6, registered, matched, active, busy 0>
    {
      "sessionID" = 7480230232219
      "idProduct" = 24857
      "USB Product Name" = "NIBE EMMY COM"
      "idVendor" = 1003
      "USB Serial Number" = "0123456789AF"
      "locationID" = 1048576
    }
    +-o IOUSBHostInterface@0  <class IOUSBHostInterface, id 0x1000456ea, registered>
        {
          "idProduct" = 24857
          "idVendor" = 1003
          "sessionID" = 1
        }
+-o Keyboard@01000000  <class IOUSBHostDevice, id 0x1000456f0, registered>
    {
      "sessionID" = 99
      "idProduct" = 1
      "idVendor" = 1452
    }
"""


class FakePump:
    """Answers like the F1345 console while RTS is high; records every line it receives."""

    def __init__(self, master):
        self.master = master
        self.rts = False
        self.lines, self.violations, self.replies = [], [], []
        self.regs = {47206: -60, 47540: 60, 47011: 1, 40940: -925, 40004: -3, 40969: 144427, 40965: 0,
                     40967: 0, 43427: 20, 43426: 60, 40008: -32768, 44396: -2147483648, 49228: -60,
                     49229: -200, 43071: 666}
        self.exists = set(self.regs) | set(range(40000, 40100)) | {40500, 40501, 41000}
        self.typed = {48257: "TYPE-ERR"}
        self.drop = set()
        self.mute = set()  # Commands that are carried out but not answered.
        self.stop = threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def answer(self, words):
        v = words[0]
        if v == "b":
            return "1, version: 8670R2, F1345-30"
        if v == "RV":
            return "8670, 31, 36"
        if v == "QR":
            return "06529800000001"
        if v == "AI":
            return (f"Year 2026 Month 12 Day 15\r\nHour 14 Minute 59 Second 35\r\nDLS 1\r\n"
                    f"TZ Helsinki W-Offset 120 S-Offset 180\r\nUnixtime {int(time.time()) - 3486}")
        if v == "RT":
            return ";".join(["215"] * 28) + ";"
        if v == "RI":
            return "".join(f"{self.regs.get(int(r), 0)} " for r in words[1:])
        if v == "RL":
            return "".join(f"{self.typed.get(int(r)) or (self.regs.get(int(r), 0) if int(r) in self.exists else 'ERR')} "
                           for r in words[1:])
        if v == "WI":
            self.regs[int(words[1])] = int(words[2])
            self.regs[40969] += 1
            return "1"
        return "ERR"

    def run(self):
        buf = b""
        while not self.stop.is_set():
            try:
                data = os.read(self.master, 4096)
            except OSError:
                return
            buf += data
            while b"\r\n" in buf:
                line, buf = buf.split(b"\r\n", 1)
                text = line.decode()
                self.lines.append(text)
                if not text:
                    continue
                if not self.rts:
                    self.violations.append("disarmed: " + text)
                    continue
                if text in self.drop:
                    self.drop.discard(text)
                    continue
                out = (self.answer(text.split()) + "\r\n").encode()
                if text in self.mute:
                    continue
                self.replies.append(out)
                time.sleep(0.001)
                os.write(self.master, out)


@unittest.skipUnless(sys.platform == "darwin", "the session process targets macOS")
class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {k: getattr(es, k) for k in ("ARM_WAIT", "DISARM_WAIT", "QUIET", "TIMEOUT", "WRITE_GAP",
                                                    "FIRST", "LAST")}
        es.ARM_WAIT, es.DISARM_WAIT, es.QUIET, es.TIMEOUT = 0.01, 0.01, 0.01, 0.5
        self.saved_modem, self.saved_lines = es.Console.modem, es.Console.lines
        master, slave = os.openpty()
        self.path = os.ttyname(slave)
        os.close(slave)
        self.master = master
        self.pump = FakePump(master)
        pump = self.pump
        state = {"dtr": False, "gone": False}
        self.state = state

        def modem(console):
            if state["gone"]:
                raise es.DeviceGone("USB device gone")
            return {"rts": pump.rts, "dtr": state["dtr"]}

        def lines(console, rts=None, dtr=None):
            if rts is not None:
                pump.rts = rts
            if dtr is not None:
                state["dtr"] = dtr

        es.Console.modem, es.Console.lines = modem, lines
        self.tmp = Path(tempfile.mkdtemp())
        self.log = []
        self.console = es.Console(self.path, lambda kind, data=None, **kw: self.log.append((kind, data, kw)))
        self.console.open()
        self.pump.rts = True  # the kernel raises RTS on open
        writable = {47206: (-1000, -30), 47011: (-10, 10), 40940: (-30000, 30000)}
        self.holder = es.Holder(self.console, "F1345", writable, self.console.log)
        self.holder.start()

    def tearDown(self):
        self.pump.stop.set()
        es.Console.modem, es.Console.lines = self.saved_modem, self.saved_lines
        for k, v in self.saved.items():
            setattr(es, k, v)
        if self.console.fd is not None:
            os.close(self.console.fd)
        os.close(self.master)

    def check_wire(self):
        self.assertEqual(self.pump.violations, [])
        for line in self.pump.lines:
            self.assertLessEqual(len(line), es.MAX_LINE, line)
            if line:
                self.assertIn(line.split()[0], READ, line)
                if line.split()[0] in ("RI", "RL"):
                    self.assertLessEqual(len(line.split()) - 1, es.BATCH, line)
        for reply in self.pump.replies:  # one-line replies; AI sends five short lines
            if reply.count(b"\r\n") == 1:
                self.assertLess(len(reply), 64, reply)


class SessionTest(Base):
    def test_ioreg(self):
        devs = es.parse_ioreg(IOREG)
        self.assertEqual(devs, [{"name": "NIBE EMMY COM", "serial": "0123456789AF", "session": 7480230232219,
                                 "location": "1048576"}])

    def test_identity_and_idle(self):
        self.assertEqual(self.holder.error, "")
        self.assertEqual(self.holder.identity["product"], "F1345-30")
        self.assertEqual(self.holder.identity["rv"], [8670, 31, 36])
        self.assertAlmostEqual(self.holder.clock["drift"], -3486, delta=2)
        self.assertFalse(self.pump.rts)
        self.assertEqual(self.pump.lines[-1], "")

    def test_reads_arm_and_disarm(self):
        res = self.holder.handle({"op": "read", "verb": "RI", "regs": [40004, 47206, 44396, 40008, 40940, 43427, 40969]})
        self.assertEqual(res["values"]["44396"], -2147483648)
        self.assertEqual(res["values"]["40004"], -3)
        res = self.holder.handle({"op": "read", "verb": "RL", "regs": [40500, 40501, 40502, 48257, 41000]})
        self.assertEqual(res["values"], {"40500": 0, "40501": 0, "40502": None, "48257": "TYPE-ERR", "41000": 0})
        self.assertFalse(self.pump.rts)
        with self.assertRaises(es.ConsoleError):
            self.holder.handle({"op": "read", "verb": "RM", "regs": [40004]})
        with self.assertRaises(es.ConsoleError):
            self.holder.handle({"op": "read", "regs": [1]})
        self.check_wire()

    def test_write_guard(self):
        es.WRITE_GAP = 0
        for req in ({"reg": 45171, "value": 1}, {"reg": 47206, "value": -20}, {"reg": 47206, "value": "-61"},
                    {"reg": 47206, "value": -61}, {"reg": 47206, "value": -61, "expect": -60.0},
                    {"reg": 47206, "value": -61, "expect": -59}):
            with self.assertRaises(es.ConsoleError, msg=req):
                self.holder.handle({"op": "write", **req})
        self.assertFalse(any(x.startswith("WI") for x in self.pump.lines))
        res = self.holder.handle({"op": "write", "reg": 47206, "value": -61, "expect": -60})
        self.assertTrue(res["ok"])
        self.assertEqual((res["before"], res["readback"]), (-60, -61))
        self.assertEqual((res["eeprom_before"]["40969"], res["eeprom_after"]["40969"]), (144427, 144428))
        self.assertFalse(self.pump.rts)
        es.WRITE_GAP = 60
        with self.assertRaises(es.ConsoleError):
            self.holder.handle({"op": "write", "reg": 47206, "value": -60, "expect": -61})
        self.check_wire()

    def test_lost_write_reply_is_settled_by_the_readback(self):
        es.WRITE_GAP, es.TIMEOUT = 0, 0.1
        self.pump.mute.add("WI 47206 -61")
        res = self.holder.handle({"op": "write", "reg": 47206, "value": -61, "expect": -60})
        self.assertEqual((res["ok"], res["readback"]), (True, -61))
        self.assertIn("No reply", res["error"])
        self.pump.drop.add("WI 47206 -62")
        res = self.holder.handle({"op": "write", "reg": 47206, "value": -62, "expect": -61})
        self.assertEqual((res["ok"], res["readback"]), (False, -61))
        self.assertEqual(sum(x.startswith("WI") for x in self.pump.lines), 2)
        self.assertFalse(self.console.failed)
        self.check_wire()

    def test_write_without_a_readback_is_unconfirmed_not_refused(self):
        es.TIMEOUT = 0.05
        real, saved = self.console.cmd, []

        def silent(line, lines=1, write=False):
            if saved:
                self.pump.mute.add(line)
            if line.startswith("WI"):
                saved.append(line)
                self.pump.mute.add(line)
            return real(line, lines, write)
        self.console.cmd = silent
        res = self.holder.handle({"op": "write", "reg": 47206, "value": -61, "expect": -60})
        self.assertEqual((res["ok"], res["readback"]), (False, None))
        self.assertTrue(self.holder.sent)
        self.assertTrue(self.console.failed)
        kind, _, logged = [x for x in self.log if x[0] == "write"][-1]
        self.assertEqual((logged["value"], logged["readback"]), (-61, None))
        self.assertEqual(len(saved), 1)

    def test_timeout_then_resync(self):
        self.pump.drop.add("RI 40004")
        with self.assertRaises(es.ConsoleError):
            self.holder.handle({"op": "read", "regs": [40004]})
        self.assertTrue(self.console.failed)
        self.assertFalse(self.pump.rts)
        with self.assertRaises(es.ConsoleError):
            self.holder.handle({"op": "read", "regs": [40004]})
        self.assertEqual(self.holder.handle({"op": "resync"}), {"ok": True})
        self.assertEqual(self.holder.handle({"op": "read", "regs": [40004]})["values"], {"40004": -3})
        self.check_wire()

    def test_wrong_model_stays_open_and_idle(self):
        holder = es.Holder(self.console, "F1355", {}, self.console.log)
        self.console.arm()
        holder.start()
        self.assertIn("F1345-30", holder.error)
        self.assertFalse(self.pump.rts)
        self.assertIsNotNone(self.console.fd)
        with self.assertRaises(es.ConsoleError):
            holder.handle({"op": "read", "regs": [40004]})

    def test_device_gone_ends_service(self):
        sock = self.tmp / "s.sock"
        result = {}

        def run():
            try:
                es.serve(self.holder, sock)
            except es.DeviceGone as e:
                result["gone"] = str(e)

        t = threading.Thread(target=run)
        t.start()
        for _ in range(100):
            if sock.exists():
                break
            time.sleep(0.02)
        self.state["gone"] = True
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertIn("gone", result)
        self.assertFalse(sock.exists())


class ServiceTest(Base):
    def setUp(self):
        super().setUp()
        regs = {}
        for _, pts in nibe_emmy.GROUPS:
            for r, _ in pts:
                regs[r] = {"title": f"R{r}", "size": "s16", "factor": 10, "unit": "°C"}
        for f in nibe_emmy.COMPRESSOR:
            for r in f[2:]:
                regs[r] = {"title": f"C{r}", "size": "u8", "factor": 1}
        for r in nibe_emmy.EXTRA:
            regs.pop(r, None)
        regs[43427]["mappings"] = {"20": "Stopped", "60": "Running"}
        regs[47206] = {"title": "DM start heating", "size": "s16", "factor": 1, "min": -1000, "max": -30,
                       "default": -60, "write": True}
        regs[47540] = {"title": "Heat DM diff", "size": "s16", "factor": 1, "min": 10, "max": 2000,
                       "default": 60, "write": True}
        regs[40940] = {"title": "Degree Minutes (32 bit)", "size": "s32", "factor": 10, "unit": "DM",
                       "min": -30000, "max": 30000, "default": 0, "write": True}
        regs[40008] = {"title": "BT2", "size": "s16", "factor": 10, "unit": "°C"}
        doc = {"model": "F1345", "source": "test", "registers": {str(k): v for k, v in regs.items()},
               "candidates": {"40500": [{"model": "F1355", "title": "Hidden thing", "unit": "", "factor": 1}]}}
        root = self.tmp / "root"
        root.mkdir()
        (root / "nibe_f1345.json").write_text(json.dumps(doc))
        self.svc = nibe_emmy.Service(root, self.tmp / "data")
        self.svc.sock = self.tmp / "s.sock"
        self.server = threading.Thread(target=self.serve, daemon=True)
        self.server.start()
        for _ in range(100):
            if self.svc.session():  # The socket file exists before the server listens.
                break
            time.sleep(0.02)
        self.saved_find = es.find_device
        es.find_device = lambda: {"name": "NIBE EMMY COM", "serial": "0123456789AF", "session": 1,
                                  "location": "", "port": self.path, "age": 900.0}
        es.WRITE_GAP = 0

    def serve(self):
        try:
            es.serve(self.holder, self.svc.sock)
        except es.DeviceGone:
            pass

    def tearDown(self):
        self.holder.stop = True
        self.server.join(3)
        es.find_device = self.saved_find
        super().tearDown()

    def wait_job(self):
        for _ in range(500):
            st = self.svc.handle("job", {})
            if not st["running"]:
                return st
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_device_and_overview(self):
        d = self.svc.handle("device", {})
        self.assertTrue(d["present"])
        self.assertEqual(d["wait"], 0)
        self.assertEqual(d["session"]["identity"]["product"], "F1345-30")
        o = self.svc.handle("overview", {})
        self.assertEqual([t["dm"] for t in o["thresholds"]], [-60, -120])
        self.assertEqual(o["dm"], -92.5)
        comp = {c["key"]: c for c in o["compressors"]}
        self.assertEqual(comp["state"]["EP14"]["text"], "Stopped")
        self.assertEqual(comp["start_dm"]["EP14"]["raw"], -200)
        rows = {r["reg"]: r for g in o["groups"] for r in g["rows"]}
        self.assertEqual(rows[40969]["raw"], 144427)
        self.assertEqual(self.svc.handle("history", {})["rows"][0][1], -92.5)
        self.check_wire()

    def test_home_assistant_relay_uses_existing_session(self):
        import ha_relay
        message = json.loads(ha_relay.packet(self.svc))
        self.assertEqual(message["model"], "F1345")
        self.assertEqual(message["values"]["40940"], -92.5)
        self.assertEqual(message["values"]["40004"], -0.3)
        self.assertEqual(message["values"]["43427"], 20)
        self.assertNotIn("identity", message)
        self.assertFalse(any(line.startswith("WI ") for line in self.pump.lines))
        self.check_wire()

    def test_settings_write_undo_and_log(self):
        s = self.svc.handle("settings", {"fresh": True})
        row = next(r for r in s["rows"] if r["reg"] == 47206)
        self.assertEqual(row["raw"], -60)
        with self.assertRaises(RuntimeError):
            self.svc.handle("write", {"reg": 47206, "value": -61, "expect": -60})
        self.svc.handle("allow", {"on": True})
        for bad in ({"reg": 47206, "value": -5}, {"reg": 47206, "value": -60.5}, {"reg": 43427, "value": 60},
                    {"reg": 40004, "value": 1.0}, {"reg": 47206, "value": True},
                    {"reg": 47206, "value": -61}, {"reg": 47206, "value": -61, "expect": None}):
            with self.assertRaises(ValueError, msg=bad):
                self.svc.handle("write", bad)
        e = self.svc.handle("write", {"reg": 47206, "value": -61, "expect": -60})
        self.assertTrue(e["ok"])
        self.assertEqual(self.pump.regs[47206], -61)
        dm = self.svc.handle("write", {"reg": 40940, "value": -100.0, "expect": -925})
        self.assertEqual((dm["before"], dm["readback"]), (-925, -1000))
        undo = self.svc.handle("undo", {"id": e["id"]})
        self.assertTrue(undo["ok"])
        self.assertEqual(undo["undo_of"], e["id"])
        self.assertEqual(self.pump.regs[47206], -60)
        log = self.svc.handle("writes", {})["rows"]
        self.assertEqual([w["reg"] for w in log], [47206, 40940, 47206])
        self.assertEqual(oct((self.tmp / "data" / "NIBE" / "writes.jsonl").stat().st_mode & 0o777), "0o600")
        self.svc.handle("allow", {"on": False})
        with self.assertRaises(RuntimeError):
            self.svc.handle("undo", {"id": dm["id"]})
        self.check_wire()

    def test_refused_write_leaves_the_log_as_it_was(self):
        self.svc.handle("allow", {"on": True})
        first = self.svc.handle("write", {"reg": 47206, "value": -61, "expect": -60})
        es.WRITE_GAP = 60
        with self.assertRaisesRegex(nibe_emmy.NotSent, "Wait"):
            self.svc.handle("write", {"reg": 47206, "value": -62, "expect": -61})
        es.WRITE_GAP = 0
        with self.assertRaisesRegex(nibe_emmy.NotSent, "has changed"):
            self.svc.handle("write", {"reg": 47206, "value": -62, "expect": -60})
        self.assertEqual([w["id"] for w in self.svc.handle("writes", {})["rows"]], [first["id"]])

    def test_lost_session_keeps_the_write_in_the_log(self):
        self.svc.handle("allow", {"on": True})
        self.svc.handle("settings", {"fresh": True})
        real = self.svc.call

        def lost(req, timeout=60.0):
            real(req, timeout)  # The session writes the value, but its answer never arrives.
            raise RuntimeError("The session did not answer")
        self.svc.call = lost
        with self.assertRaisesRegex(RuntimeError, "could not be confirmed"):
            self.svc.handle("write", {"reg": 47206, "value": -61, "expect": -60})
        self.svc.call = real
        entry, = self.svc.handle("writes", {})["rows"]
        self.assertEqual((entry["before"], entry["value"], entry["readback"], entry["ok"]), (-60, -61, None, False))
        rows = {r["reg"]: r for r in self.svc.handle("settings", {})["rows"]}
        self.assertIsNone(rows[47206]["raw"])  # The page asks for a fresh reading.
        undo = self.svc.handle("undo", {"id": entry["id"]})
        self.assertEqual((undo["ok"], self.pump.regs[47206]), (True, -60))
        with (self.tmp / "data" / "NIBE" / "writes.jsonl").open("a") as f:
            f.write('{"id": "cut')
        self.assertEqual(len(self.svc.handle("writes", {})["rows"]), 2)
        self.check_wire()

    def test_nothing_is_sent_without_a_log(self):
        self.svc.handle("allow", {"on": True})
        (self.tmp / "data" / "NIBE" / "writes.jsonl").mkdir()
        with self.assertRaises(OSError):
            self.svc.handle("write", {"reg": 47206, "value": -61, "expect": -60})
        self.assertFalse(any(line.startswith("WI") for line in self.pump.lines))

    def test_snapshots_diff_discovery(self):
        st = self.svc.handle("snapshot", {"wide": False, "label": "before"})
        self.assertTrue(st["running"])
        self.assertEqual(self.wait_job()["error"], "")
        time.sleep(1.1)
        self.pump.regs[47011] = 3
        self.svc.handle("snapshot", {"wide": False, "label": "after"})
        self.assertEqual(self.wait_job()["error"], "")
        snaps = self.svc.handle("snapshots", {})["rows"]
        self.assertEqual([s["label"] for s in snaps], ["after", "before"])
        diff = self.svc.handle("diff", {"a": snaps[1]["id"], "b": snaps[0]["id"]})
        self.assertEqual([r["reg"] for r in diff["rows"]], [47011])
        old = self.tmp / "data" / "NIBE" / "snapshots" / "20260101-000000.json"
        old.write_text(json.dumps({"id": "20260101-000000", "time": "2026-01-01T00:00:00+00:00", "label": "",
                                   "kind": "kartta", "values": {}}), encoding="utf-8")
        self.assertEqual([s["kind"] for s in self.svc.handle("snapshots", {})["rows"]], ["map", "map", "map"])
        with self.assertRaises(ValueError):
            self.svc.handle("diff", {"a": "../../etc", "b": snaps[0]["id"]})
        self.svc.handle("snapshot", {"wide": True, "label": ""})
        self.assertIn("Find the registers first", self.wait_job()["error"])
        es.FIRST, es.LAST = 40400, 41099
        self.svc.handle("discover", {})
        st = self.wait_job()
        es.FIRST, es.LAST = self.saved["FIRST"], self.saved["LAST"]
        self.assertEqual(st["error"], "")
        hidden = self.svc.handle("hidden", {})
        regs = [r["reg"] for r in hidden["rows"]]
        self.assertEqual(regs, [40500, 40501, 40965, 40967, 40969, 41000])
        self.assertEqual(hidden["rows"][2]["known"], "EEPROM failures, total")
        self.assertEqual(hidden["rows"][0]["candidates"], ["F1355: Hidden thing"])
        self.svc.handle("snapshot", {"wide": True, "label": "wide"})
        self.assertEqual(self.wait_job()["error"], "")
        wide = self.svc.handle("snapshot-rows", {"id": self.svc.handle("snapshots", {})["rows"][0]["id"]})
        self.assertTrue(any(r["reg"] == 41000 and r["hidden"] for r in wide["rows"]))
        self.check_wire()


@unittest.skipUnless(sys.platform == "darwin", "the session process targets macOS")
class SlowOpenTest(unittest.TestCase):
    """An open that waited for a lost SET_LINE_CODING: nothing more is sent and the port stays open."""

    def test_slow_open_sends_nothing_and_keeps_port(self):
        master, slave = os.openpty()
        path = os.ttyname(slave)
        os.close(slave)
        pump = FakePump(master)
        real_open, line_calls, log = os.open, [], []
        saved = es.SLOW_OPEN, es.Console.lines

        def slow_open(p, flags, *args):
            if p == path:
                time.sleep(0.05)
            return real_open(p, flags, *args)

        es.SLOW_OPEN = 0.01
        es.Console.lines = lambda console, rts=None, dtr=None: line_calls.append((rts, dtr))
        console = es.Console(path, lambda kind, data=None, **kw: log.append(kind))
        try:
            with mock.patch.object(es.os, "open", slow_open):
                with self.assertRaises(es.SlowOpen):
                    console.open()
            self.assertIsNotNone(console.fd)
            self.assertFalse(console.armed)
            self.assertEqual(log, ["opened", "open-slow"])
            self.assertEqual(line_calls, [])
            time.sleep(0.05)
            self.assertEqual(pump.lines, [])
        finally:
            es.SLOW_OPEN, es.Console.lines = saved
            pump.stop.set()
            if console.fd is not None:
                os.close(console.fd)
            os.close(master)


class MapTest(unittest.TestCase):
    def test_convert_wheel(self):
        tmp = Path(tempfile.mkdtemp())
        wheel = tmp / "nibe-2.25.0-py3-none-any.whl"
        f1345 = {"40004": {"title": "BT1", "size": "s16", "factor": 10, "unit": "°C"},
                 "47206": {"title": "DM start", "size": "s16", "factor": 1, "min": -1000.0, "max": -30.0,
                           "default": -60.0, "write": True},
                 "45171": {"title": "Alarm Reset", "size": "u8", "factor": 1, "write": True}}
        f1355 = {"49228": {"title": "DM start value EP15", "size": "s16", "factor": 1}, "40004": {"title": "x"}}
        with zipfile.ZipFile(wheel, "w") as z:
            z.writestr("nibe/data/f1345.json", json.dumps(f1345))
            z.writestr("nibe/data/f1355.json", json.dumps(f1355))
            z.writestr("nibe-2.25.0.dist-info/METADATA", "Name: nibe\nVersion: 2.25.0\n")
            z.writestr("nibe-2.25.0.dist-info/licenses/LICENSE", "LGPL text")
        doc, lic = nibe_map.convert(wheel)
        self.assertEqual(lic, "LGPL text")
        self.assertEqual(doc["source"], "nibe 2.25.0 nibe/data/f1345.json")
        self.assertEqual(doc["registers"]["47206"]["min"], -1000)
        self.assertTrue(doc["registers"]["47206"]["write"])
        self.assertFalse(doc["registers"]["45171"]["write"])
        self.assertEqual(list(doc["candidates"]), ["49228"])


if __name__ == "__main__":
    unittest.main()
