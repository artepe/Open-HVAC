import base64
import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

try:  # the app's own read-only outool; the editor functions never open a connection
    from outool.rpc import DEVICE  # noqa: F401
except ImportError:
    rpc = types.ModuleType("outool.rpc")
    rpc.Client = type("Client", (), {})
    rpc.DEVICE = 0x20000004
    rpc.opaque = rpc.record = rpc.reply = rpc.words = lambda *a, **k: None
    package = types.ModuleType("outool")
    package.rpc = rpc
    sys.modules["outool"], sys.modules["outool.rpc"] = package, rpc

import ouman_image  # noqa: E402
import ouflex_display  # noqa: E402

VGA = [(0, 0, 0), (128, 0, 0), (0, 128, 0), (128, 128, 0), (0, 0, 128), (128, 0, 128), (0, 128, 128),
       (192, 192, 192), (128, 128, 128), (255, 0, 0), (0, 255, 0), (255, 255, 0), (0, 0, 255),
       (255, 0, 255), (0, 255, 255), (255, 255, 255)]


def start_bmp(ink=0):
    """240 x 64, 4 bit, the vendor header layout: 118-byte header, VGA palette, white field."""
    body = bytes([0xFF]) * (120 * 64)
    body = bytes([ink << 4 | 15]) + body[1:]
    head = bytearray(54)
    head[0:2] = b"BM"
    head[2:6] = (118 + len(body)).to_bytes(4, "little")
    head[10:14] = (118).to_bytes(4, "little")
    head[14:18] = (40).to_bytes(4, "little")
    head[18:22] = (240).to_bytes(4, "little")
    head[22:26] = (64).to_bytes(4, "little")
    head[26:28] = (1).to_bytes(2, "little")
    head[28:30] = (4).to_bytes(2, "little")
    palette = b"".join(bytes([b, g, r, 0]) for r, g, b in VGA)
    return bytes(head) + palette + body


class Display(ouflex_display.OuflexDisplay):
    def __init__(self, folder):
        self.dir = Path(folder)
        self.audit = None


class StartImageEditor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tool = Display(self.tmp.name)
        self.slot = 1000
        self.vendor = start_bmp()
        self.ref = (bytes(self.slot) + self.vendor + b"tail" * 50)
        digest = hashlib.sha256(self.ref).hexdigest()
        self.saved = dict(ouflex_display.REFERENCE)
        ouflex_display.REFERENCE.clear()
        ouflex_display.REFERENCE[digest] = dict(version="2.3.2", size=len(self.ref), slot=self.slot, source="test")
        (self.tool._ddir() / "reference" / "UI.bin").write_bytes(self.ref)

    def tearDown(self):
        ouflex_display.REFERENCE.clear()
        ouflex_display.REFERENCE.update(self.saved)
        self.tmp.cleanup()

    def test_levels_are_black_and_white(self):
        self.assertEqual(ouman_image.info(self.vendor)["levels"], [255, 0])
        out = self.tool.do_display_image({})
        self.assertEqual((out["width"], out["height"], out["levels"], out["current_is_vendor"]), (240, 64, [255, 0], True))

    def test_encode_keeps_vendor_header_and_passes_check(self):
        grey = bytes([255]) * (240 * 64)
        grey = bytes([0]) * 240 + grey[240:]  # a black top row
        out = self.tool.do_display_encode({"grey": base64.b64encode(grey).decode()})
        bmp = base64.b64decode(out["image"])
        self.assertEqual(len(bmp), 7798)
        self.assertEqual(bmp[:118], self.vendor[:118])
        self.assertEqual(ouflex_display.check_bmp(bmp), [])
        report = self.tool.do_display_check({"image": out["image"]})
        self.assertTrue(report["only_image_changed"])
        with self.assertRaises(ValueError):
            self.tool.do_display_encode({"grey": base64.b64encode(bytes(10)).decode()})

    def test_editor_starts_from_last_written_picture(self):
        written = start_bmp(ink=0)
        written = written[:118] + bytes([0x00]) * 120 + written[238:]  # bottom row black
        pkg = self.ref[:self.slot] + written + self.ref[self.slot + 7798:]
        digest = hashlib.sha256(pkg).hexdigest()
        (self.tool._ddir() / "staged" / f"{digest}.bin").write_bytes(pkg)
        with open(self.tool._ddir() / "journal.jsonl", "a") as f:
            f.write(json.dumps(dict(action="write", package=digest, status=0)) + "\n")
        out = self.tool.do_display_image({})
        self.assertFalse(out["current_is_vendor"])
        with open(self.tool._ddir() / "journal.jsonl", "a") as f:
            f.write(json.dumps(dict(action="write", package="f" * 64, status=0)) + "\n")
        self.assertTrue(self.tool.do_display_image({})["current_is_vendor"])  # missing package: vendor

    def write(self, upload):
        """Send a staged package with `upload` as the controller's answer."""
        digest = hashlib.sha256(self.ref).hexdigest()
        (self.tool._ddir() / "staged" / f"{digest}.bin").write_bytes(self.ref)
        self.tool.client = lambda d: types.SimpleNamespace(host="192.0.2.10")
        client = types.SimpleNamespace(host="192.0.2.10", upload_ui=upload, runcommand=lambda script: True)
        with mock.patch.object(ouflex_display, "DisplayClient", lambda host, timeout: client):
            return self.tool.do_display_write(dict(package_sha256=digest, authorized=True, programming_mode=True))

    def test_lost_display_transfer_stays_in_the_journal(self):
        before = []

        def lost(data):
            before.extend(self.tool.do_display_journal({})["rows"])
            raise TimeoutError("timed out")
        with self.assertRaisesRegex(ValueError, "may or may not be on the display.*restarted: True"):
            self.write(lost)
        self.assertEqual([(r["action"], r["status"]) for r in before], [("write", None)])
        last = self.tool.do_display_journal({})["rows"][-1]
        self.assertEqual((last["status"], last["error"], last["platform_started"]), (None, "timed out", True))
        self.assertTrue(self.tool.do_display_image({})["current_is_vendor"])

    def test_display_transfer_result(self):
        self.assertEqual(self.write(lambda data: 0)["status"], 0)
        with self.assertRaisesRegex(ValueError, "status -1"):
            self.write(lambda data: -1)
        with open(self.tool._ddir() / "journal.jsonl", "a") as f:
            f.write('{"action": "wri')  # cut short by a crash
        self.assertEqual([r["status"] for r in self.tool.do_display_journal({})["rows"]], [None, 0, None, -1])


if __name__ == "__main__":
    unittest.main()
