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

    def test_eh800_tuning_units_and_unconfirmed_d_time(self):
        from eh800_tool import scale_hint, explain_of
        for loop in ("L1_", "L2_"):
            self.assertEqual(scale_hint(loop + "SAATIMEN_P_ALUE", 2, 600), (1.0, "°C", 0))
            self.assertEqual(scale_hint(loop + "SAATIMEN_I_AIKA", 5, 300), (1.0, "s", 0))
            self.assertEqual(scale_hint(loop + "SAATIMEN_D_AIKA", 0, 100), (1.0, "", 0))
            key = loop + "MENOVEDEN_MAKS_MUUTOSNOPEUS"
            self.assertEqual(scale_hint(key, 1, 50), (0.1, "°C/min", 1))
            self.assertIn("per minute", explain_of(key))
        self.assertEqual(scale_hint("TRENDI_PAIVITYS_JAKSO", 30, 21600), (1.0, "s", 0))
        self.assertEqual(scale_hint("L2_MOOTTORIN_AJOAIKA", 5, 300), (1.0, "s", 0))
        self.assertEqual(scale_hint("MP_SUUNNANVAIHTO_VALYS", 0, 150), (0.1, "%", 1))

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

    def test_stored_padding_blocks_renaming_and_undo(self):
        args = dict(id=131, text="Lattia", authorized=True, expected="L1")
        self.dev.files["suomi.edt"] = b"230|L1\r\n" + b"\x1a" * 120
        with self.assertRaisesRegex(ValueError, "padding"):
            self.tool.handle("rename", args)
        self.assertFalse(self.dev.writes)
        self.dev.files["suomi.edt"] = b"230|L1\r\n"
        self.dev.download_from_device = lambda name: self.dev.files[name].ljust(128, b"\x1a")
        out = self.tool.handle("rename", args)
        self.assertEqual(out["result"], "ok")
        self.dev.files["suomi.edt"] += b"\x1a"
        with self.assertRaisesRegex(ValueError, "padding"):
            self.tool.handle("undo", dict(undo=out["id"], authorized=True))
        self.assertEqual(len(self.dev.writes), 1)

    def test_rename_and_undo(self):
        out = self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": "L1"})
        self.assertEqual((out["result"], out["previous"], out["readback"]), ("ok", "L1", "Lattia"))
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual((back["result"], back["readback"]), ("ok", "L1"))

    def test_undo_of_two_word_name_is_partial_and_says_so(self):
        out = self.tool.handle("rename", {"id": 9, "text": "Kattila", "authorized": True, "expected": "Mittaus 9"})
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual((back["result"], back["readback"]), ("partial", "Mittaus"))
        self.assertIn("only the first", back["note"])

    def test_unclear_reply_is_settled_by_readback(self):
        original = self.dev.set_text

        def garbled(pid, text):
            original(pid, text)
            raise RuntimeError("Unexpected EH-800 response")

        self.dev.set_text = garbled
        out = self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": "L1"})
        self.assertEqual((out["result"], out["readback"]), ("ok", "Lattia"))
        self.assertEqual(sum(1 for w in self.dev.writes if w[0] == "text"), 1)
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual(back["readback"], "L1")

    def test_rename_needs_the_name_the_user_saw(self):
        for expected in (None, "L2"):
            with self.assertRaises(ValueError):
                self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": expected})
        self.assertEqual(self.dev.writes, [])

    def test_undo_keeps_a_newer_name(self):
        out = self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": "L1"})
        self.dev.texts[131][1] = "Patterit"
        with self.assertRaises(ValueError):
            self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual(self.dev.texts[131][1], "Patterit")

    def test_name_without_a_readback_stays_in_the_change_log(self):
        def unplugged(pid, text):
            self.dev.texts[pid][1] = text
            self.dev.get_text = lambda pid: (_ for _ in ()).throw(OSError("unplugged"))
            raise OSError("unplugged")

        self.dev.set_text = unplugged
        with self.assertRaises(ValueError):
            self.tool.handle("rename", {"id": 131, "text": "Lattia", "authorized": True, "expected": "L1"})
        entry, = self.tool.changes()
        self.assertEqual((entry["previous"], entry["written"], entry["result"]), ("L1", "Lattia", "unknown"))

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

    def test_broken_transfer_is_logged_with_its_backup_and_can_be_undone(self):
        original, upload = self.dev.files["set_bg.bmp"], self.dev.upload_to_device

        def broken(name, data):
            upload(name, data[:len(data) // 2] + original[len(data) // 2:])
            raise RuntimeError("Block 5 not acknowledged (ACK)")

        self.dev.upload_to_device = broken
        out = self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": self.grey("set_bg.bmp", 0),
                                               "authorized": True})
        self.assertEqual((out["result"], out["error"]), ("mismatch", "Block 5 not acknowledged (ACK)"))
        self.dev.upload_to_device = upload
        back = self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual((back["result"], self.dev.files["set_bg.bmp"]), ("ok", original))

    def test_undo_keeps_a_newer_image(self):
        out = self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": self.grey("set_bg.bmp", 0),
                                               "authorized": True})
        self.tool.handle("image_write", {"name": "set_bg.bmp", "grey": self.grey("set_bg.bmp", 255),
                                         "authorized": True})
        newer = self.dev.files["set_bg.bmp"]
        with self.assertRaises(ValueError):
            self.tool.handle("undo", {"undo": out["id"], "authorized": True})
        self.assertEqual(self.dev.files["set_bg.bmp"], newer)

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
