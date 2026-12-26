import base64
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

try:
    import serial  # noqa: F401  (the EH-800 driver imports pyserial)
except ImportError:  # pragma: no cover
    serial = None

import ouman_image  # noqa: E402
from test_ouman_usb import b2_file  # noqa: E402


class FakeEH800:
    """Text properties keep the first word, files are stored in 128-byte XModem blocks."""

    def __init__(self):
        self.texts = {131: ["L1_NIMI", "L1"], 9: ["MITTAUS9_NIMI", "Mittaus 9"]}
        self.files = {"set_bg.bmp": b2_file(100, 48), "start.bmp": b2_file(240, 64)}
        self.writes = []

    def get_text(self, pid):
        if pid not in self.texts:
            raise RuntimeError("no answer")
        name, text = self.texts[pid]
        return dict(id=pid, name=name, text=text)

    def set_text(self, pid, text):
        self.writes.append(("text", pid, text))
        self.texts[pid][1] = text.split(" ")[0]
        return self.get_text(pid)

    def list_files(self):
        return dict(files=[dict(name=n, size=len(b)) for n, b in self.files.items()])

    def download_from_device(self, name):
        return self.files[name]

    def upload_to_device(self, name, data):
        self.writes.append(("file", name, len(data)))
        self.files[name] = data + b"\x1a" * (-len(data) % 128)
        return dict(name=name, bytes=len(data), blocks=(len(data) + 127) // 128)


@unittest.skipIf(serial is None, "pyserial is missing")
class EH800Names(unittest.TestCase):
    def setUp(self):
        from eh800_tool import EH800
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = FakeEH800()
        self.tool = EH800(self.tmp.name)
        self.tool._dev = lambda d: self.dev

    def tearDown(self):
        self.tmp.cleanup()

    def test_names_and_one_word_rule(self):
        rows = {r["id"]: r for r in self.tool.handle("names", {})["rows"]}
        self.assertEqual(rows[131]["text"], "L1")
        self.assertTrue(rows[9]["several_words"])
        self.assertNotIn(401, rows)
        self.assertNotIn(402, rows)
        with self.assertRaises(ValueError):
            self.tool.handle("rename", {"id": 131, "text": "Lattia"})
        for bad in ("Lattia lämmitys", "a|b", "", "x" * 21):
            with self.assertRaises(ValueError, msg=bad):
                self.tool.handle("rename", {"id": 131, "text": bad, "authorized": True})
        with self.assertRaises(ValueError):
            self.tool.handle("rename", {"id": 402, "text": "salasana", "authorized": True})
        self.assertEqual(self.dev.writes, [])

    def test_rename_and_undo(self):
        out = self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": "L1"})
        self.assertEqual((out["result"], out["previous"], out["readback"]), ("ok", "L1", "Lattia"))
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual((back["result"], back["readback"]), ("ok", "L1"))

    def test_undo_of_two_word_name_is_partial_and_says_so(self):
        out = self.tool.handle("rename", {"id": 9, "text": "Kattila", "authorized": True})
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual((back["result"], back["readback"]), ("partial", "Mittaus"))
        self.assertIn("only the first", back["note"])

    def test_unclear_reply_is_settled_by_readback(self):
        original = self.dev.set_text

        def garbled(pid, text):
            original(pid, text)
            raise RuntimeError("Unexpected EH-800 response")

        self.dev.set_text = garbled
        out = self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True})
        self.assertEqual((out["result"], out["readback"]), ("ok", "Lattia"))
        self.assertEqual(sum(1 for w in self.dev.writes if w[0] == "text"), 1)
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual(back["readback"], "L1")

    def test_raw_file_and_edt_rewrites_are_gone(self):
        for action in ("upload", "set_text"):
            with self.assertRaises(ValueError):
                self.tool.handle(action, {"name": "suomi.edt", "authorized": True, "data": ""})


@unittest.skipIf(serial is None, "pyserial is missing")
class EH800Images(unittest.TestCase):
    def setUp(self):
        from eh800_tool import EH800
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = FakeEH800()
        self.tool = EH800(self.tmp.name)
        self.tool._dev = lambda d: self.dev

    def tearDown(self):
        self.tmp.cleanup()

    def grey(self, name, value):
        info = ouman_image.info(self.dev.files[name])
        return base64.b64encode(bytes([value]) * (info["width"] * info["height"])).decode()

    def test_preview_decodes_b2(self):
        out = self.tool.handle("download", {"name": "set_bg.bmp"})
        self.assertEqual((out["width"], out["height"], out["format"]), (100, 48, "B2"))
        self.assertTrue(out["image"].startswith("data:image/png;base64,"))

    def test_write_keeps_header_size_and_can_be_undone(self):
        original = self.dev.files["set_bg.bmp"]
        out = self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": self.grey("set_bg.bmp", 0),
                                               "authorized": True})
        self.assertEqual(out["result"], "ok")
        changed = self.dev.files["set_bg.bmp"]
        self.assertEqual(len(changed), len(original))
        self.assertEqual(changed[:54], original[:54])
        self.assertEqual(set(ouman_image.decode(changed)[1]), {0})
        self.assertTrue(Path(out["backup"]).is_file())
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual(back["result"], "ok")
        self.assertEqual(self.dev.files["set_bg.bmp"], original)

    def test_guards(self):
        with self.assertRaises(ValueError):
            self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": self.grey("set_bg.bmp", 0)})
        with self.assertRaises(ValueError):
            self.tool.handle("image_write", {"name": "start.bmp", "grey": self.grey("start.bmp", 0),
                                             "authorized": True})
        with self.assertRaises(ValueError):
            self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": base64.b64encode(b"12").decode(),
                                             "authorized": True})
        with self.assertRaises(ValueError):
            self.tool.handle("image_write", {"name": "../objects.dat", "grey": "", "authorized": True})
        self.assertFalse(any(w[0] == "file" for w in self.dev.writes))
        out = self.tool.handle("image_write", {"name": "start.bmp", "grey": self.grey("start.bmp", 255),
                                               "authorized": True, "confirm_start": True})
        self.assertIn(out["result"], ("ok", "unchanged"))


if __name__ == "__main__":
    unittest.main()
