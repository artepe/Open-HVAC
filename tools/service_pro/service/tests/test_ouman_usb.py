import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import ouman_image  # noqa: E402
from fake_ouflexc import FakeOuflexC, tokens  # noqa: E402
from ouflexc_tool import OuflexC, normalize  # noqa: E402
from ouman_usb import OuflexConsole, allowed, check_name, parse_struct  # noqa: E402


def b2_file(width, height, fill=0):
    stride = (width * 2 + 7) // 8
    body = bytes([fill]) * (stride * height)
    head = bytearray(54)
    head[0:2] = b"B2"
    head[2:6] = (54 + len(body)).to_bytes(4, "little")
    head[10:14] = (54).to_bytes(4, "little")
    head[14:18] = (40).to_bytes(4, "little")
    head[18:22] = width.to_bytes(4, "little")
    head[22:26] = height.to_bytes(4, "little")
    head[28:30] = (2).to_bytes(2, "little")
    head[34:38] = len(body).to_bytes(4, "little")
    data = bytes(head) + body
    return data + b"\x1a" * (-len(data) % 128)


def bm4_file(width, height):
    stride = ((width * 4 + 31) // 32) * 4
    palette = b"".join(bytes([g, g, g, 0]) for g in (0, 85, 170, 255) + (255,) * 12)
    body = bytes(stride * height)
    head = bytearray(54)
    head[0:2] = b"BM"
    head[2:6] = (54 + 64 + len(body)).to_bytes(4, "little")
    head[10:14] = (54 + 64).to_bytes(4, "little")
    head[14:18] = (40).to_bytes(4, "little")
    head[18:22] = width.to_bytes(4, "little")
    head[22:26] = height.to_bytes(4, "little")
    head[26:28] = (1).to_bytes(2, "little")
    head[28:30] = (4).to_bytes(2, "little")
    head[34:38] = len(body).to_bytes(4, "little")
    head[46:50] = (16).to_bytes(4, "little")
    return bytes(head) + palette + body


class Protocol(unittest.TestCase):
    def test_parse_captured_answers(self):
        self.assertEqual(parse_struct("459 85:8#0#4.000#")["number"], 4.0)
        s = parse_struct("1 28:10#0#{8#8#S203 16M}")
        self.assertEqual((s["type"], s["text"], s["size"]), (10, "S203 16M", 8))
        self.assertEqual(parse_struct("1 31:10#0#{7#7#OuflexC}")["text"], "OuflexC")
        self.assertEqual(parse_struct("21 28:10#0#{0#0#}")["text"], "")
        self.assertIsNone(parse_struct("ERROR"))

    def test_allow_list(self):
        self.assertTrue(allowed("GETVALUESTRUCT 459 85"))
        self.assertTrue(allowed("DIR A:"))
        self.assertTrue(allowed("UPLOAD FI_valinta.bmp"))
        self.assertFalse(allowed('SETVALUE 21 28 "Lattia"'))
        self.assertTrue(allowed('SETVALUE 21 28 "Lattia menovesi"', write=True))
        self.assertTrue(allowed('SETVALUE 21 28 ""', write=True))
        for bad in ("SETVALUE 459 85 3.5", "SETVALUESTRUCT 21 28 x", "DOWNLOAD start.bmp 4470",
                    "FORMAT A:", "BOOT", "DEL start.bmp", "REMOVEFILE x", "ERASEPARAMS", "SETKEY 1",
                    "UPDATE_FIRMWARE 1", "UPLOAD config.cfg", "UPLOAD ../x.bmp", "WRITECHCAL 1 2",
                    'SETVALUE 21 77 "x"', 'SETVALUE 21 28 "a"b"', "GETVALUE 1 28\rBOOT"):
            self.assertFalse(allowed(bad, write=True), bad)

    def test_names(self):
        self.assertEqual(check_name("Lattialämmitys"), "Lattialämmitys".encode("cp1252"))
        self.assertEqual(check_name(""), b"")
        for bad in ("x" * 21, ' lead', 'a"b', "a#b", "a{b", "tab\t", "smile 🙂"):
            with self.assertRaises(ValueError, msg=bad):
                check_name(bad)

    def test_runtime_tokenizer_keeps_quoted_spaces(self):
        self.assertEqual(tokens('SETVALUE 21 28 "Lattia menovesi"'),
                         ["SETVALUE", "21", "28", "Lattia menovesi"])


class Console(unittest.TestCase):
    def setUp(self):
        self.dev = FakeOuflexC(files={"FI_valinta.bmp": b2_file(65, 54, 0x55)[:972]})
        self.dev.values[(21, 28)] = (10, "")
        self.dev.values[(21, 85)] = (8, -7.5)
        self.con = OuflexConsole(self.dev, write=True, gap=0)

    def test_identify_and_rename_round_trip(self):
        ident = self.con.identify()
        self.assertEqual((ident["model"], ident["app"], ident["hardware"]), ("S203 16M", "3.0.10", "3.6"))
        self.assertEqual(self.con.set_name(21, "Lattia menovesi"), "Lattia menovesi")
        self.assertEqual(self.con.set_name(21, ""), "")
        self.assertTrue(all(len(line.encode("cp1252")) <= 63 for line in self.dev.sent))
        self.assertTrue(all(allowed(line, write=True) for line in self.dev.sent))

    def test_read_only_console_refuses_writes(self):
        con = OuflexConsole(self.dev, write=False, gap=0)
        with self.assertRaises(PermissionError):
            con.set_name(21, "x")
        self.assertEqual(self.dev.sent, [])

    def test_directory_listing(self):
        files = self.con.dir()
        self.assertIn(dict(name="UI 3.log", size=80010), files)
        self.assertIn(dict(name="config.cfg", size=954595), files)
        self.assertEqual(len(files), 5)

    def test_xmodem_upload(self):
        data = self.con.upload("FI_valinta.bmp", size=972)
        self.assertEqual(data, self.dev.files["FI_valinta.bmp"])
        self.assertEqual(ouman_image.info(data)["width"], 65)


class Images(unittest.TestCase):
    def test_b2_and_bmp_round_trip(self):
        for data in (b2_file(65, 54), b2_file(16, 16, 0xE4), bm4_file(132, 64)):
            info, grey = ouman_image.decode(data)
            self.assertEqual(ouman_image.encode_like(data, grey), data)
            inverted = bytes(255 - g for g in grey)
            changed = ouman_image.encode_like(data, inverted)
            self.assertEqual(len(changed), len(data))
            self.assertEqual(changed[:info["offset"]], data[:info["offset"]])
            self.assertEqual(ouman_image.decode(changed)[1], bytes(255 - g for g in grey))

    def test_b2_pixel_order(self):
        data = bytearray(b2_file(4, 1))
        data[54] = 0b11100100  # pixels 0..3 = 0, 1, 2, 3 (first pixel in the lowest bits)
        self.assertEqual(ouman_image.decode(bytes(data))[1], bytes([255, 170, 85, 0]))

    def test_wrong_size_is_refused(self):
        with self.assertRaises(ouman_image.ImageError):
            ouman_image.encode_like(b2_file(16, 16), bytes(10))


class Tool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        maps = root / "maps"
        maps.mkdir()
        (maps / "s203.json").write_text(json.dumps(dict(model="S203 16M", version="3.0.10", points=[
            dict(object=21, property=85, name="Ulkolämpötila", parent="Ulkolämpötila", pointtype=6,
                 unit="°C", enum="", modbus=dict(scaling="10")),
            dict(object=21, property=661, name="Ulkolämpötila, ohjaustapa", parent="Ulkolämpötila",
                 pointtype=5, unit="", enum="0=Automaatti;1=Käsiajo", modbus=dict(scaling="1")),
            dict(object=459, property=85, name="L2 asetus", parent="L2", pointtype=13, unit="",
                 enum="", modbus=dict(scaling="10")),
        ])), "utf-8")
        self.dev = FakeOuflexC()
        self.dev.values.update({(21, 28): (10, ""), (21, 85): (8, -7.5), (21, 661): (29, 0),
                                (459, 85): (8, 4.0), (459, 28): (10, "")})
        self.tool = OuflexC(root / "data", maps_dir=maps)
        self.tool.console = lambda d, write=False: OuflexConsole(self.dev, write=write, gap=0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_discover_and_values(self):
        d = self.tool.handle("discover", {})
        self.assertTrue(d["mapped"])
        self.assertEqual(d["counts"]["names"], 1)
        rows = self.tool.handle("values", {"group": "io"})["rows"]
        self.assertEqual(rows[0]["text"], "-7.5 °C")
        manual = self.tool.handle("values", {"group": "manual"})["rows"]
        self.assertEqual(manual[0]["text"], "Automaatti")
        self.dev.values[(22, 85)] = (8, 45.25)
        first = self.tool.handle("values", {"group": "io", "limit": 1})
        self.assertEqual((first["total"], first["next"], len(first["rows"])), (1, None, 1))

    def test_rename_needs_authorization_and_only_io_objects(self):
        with self.assertRaises(ValueError):
            self.tool.handle("rename", {"object": 21, "text": "Ulko"})
        with self.assertRaises(ValueError):
            self.tool.handle("rename", {"object": 459, "text": "Ulko", "authorized": True})
        self.assertFalse(any(line.startswith("SETVALUE") for line in self.dev.sent))

    def test_rename_readback_and_undo(self):
        names = self.tool.handle("names", {})["rows"]
        self.assertEqual(names[0]["custom"], "")
        out = self.tool.handle("rename", {"object": 21, "text": "Ulkoilma", "authorized": True, "expected": ""})
        self.assertEqual((out["result"], out["readback"], out["previous"]), ("ok", "Ulkoilma", ""))
        self.assertEqual(self.dev.values[(21, 28)], (10, "Ulkoilma"))
        with self.assertRaises(ValueError):  # stale expectation is refused before writing
            self.tool.handle("rename", {"object": 21, "text": "X", "authorized": True, "expected": ""})
        back = self.tool.handle("undo", {"id": out["id"], "authorized": True})
        self.assertEqual((back["result"], back["readback"], back["undo_of"]), ("ok", "", out["id"]))
        self.assertEqual(self.dev.values[(21, 28)], (10, ""))

    def test_refused_write_is_journaled(self):
        self.dev.reject_text = True
        out = self.tool.handle("rename", {"object": 21, "text": "Ulkoilma", "authorized": True, "expected": ""})
        self.assertEqual(out["result"], "error")
        self.assertEqual(self.dev.values[(21, 28)], (10, ""))
        entry, = self.tool.handle("changes", {})["changes"]
        self.assertEqual((entry["id"], entry["result"]), (out["id"], "error"))
        with self.assertRaisesRegex(ValueError, "not written"):
            self.tool.handle("undo", {"id": out["id"], "authorized": True})

    def test_rename_needs_the_name_the_user_saw(self):
        with self.assertRaisesRegex(ValueError, "Read the names"):
            self.tool.handle("rename", {"object": 21, "text": "Ulkoilma", "authorized": True})
        self.assertFalse(any(line.startswith("SETVALUE") for line in self.dev.sent))

    def test_unplugged_during_a_rename_stays_in_the_log(self):
        write, seen = self.dev.write, []

        def unplugged(data):
            if data.startswith(b"SETVALUE"):
                seen.extend(self.tool.changes())
                write(data)  # The controller got the name before the cable came out.
                self.dev.write = gone
                raise OSError("Device not configured")
            return write(data)

        def gone(data):
            raise OSError("Device not configured")
        self.dev.write = unplugged
        out = self.tool.handle("rename", {"object": 21, "text": "Ulkoilma", "authorized": True, "expected": ""})
        self.assertEqual((out["result"], out["readback"], out["error"]),
                         ("unknown", None, "Device not configured"))
        self.assertEqual([(e["id"], e["result"]) for e in seen], [(out["id"], "unknown")])
        self.dev.write = write
        entry, = self.tool.handle("changes", {})["changes"]
        self.assertEqual((entry["previous"], entry["written"]), ("", "Ulkoilma"))
        back = self.tool.handle("undo", {"id": out["id"], "authorized": True})
        self.assertEqual((back["result"], self.dev.values[(21, 28)]), ("ok", (10, "")))

    def test_unclear_answer_still_undoable(self):
        real = self.dev._command

        def odd(line):
            real(line)
            if line.startswith("SETVALUE"):
                self.dev.out.clear()
                self.dev._say("???")
        self.dev._command = odd
        out = self.tool.handle("rename", {"object": 21, "text": "Ulkoilma", "authorized": True, "expected": ""})
        self.assertEqual((out["result"], out["readback"]), ("ok", "Ulkoilma"))
        self.dev._command = real
        back = self.tool.handle("undo", {"id": out["id"], "authorized": True})
        self.assertEqual(back["readback"], "")

    def test_normalize_both_map_styles(self):
        c203 = normalize(dict(points=[dict(objectid=20, propertyid=85, name="Ulkolämpötila", group="Mittaukset",
                                           unit="°C", decimals=1, enum="", pointtype=6),
                                      dict(objectid=None, propertyid=None, name="Vuosi", pointtype=0)]))
        self.assertEqual([(p["object"], p["decimals"]) for p in c203], [(20, 1)])


if __name__ == "__main__":
    unittest.main()
