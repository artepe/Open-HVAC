"""Synthetic documents and a fake USB peer only. No local captures."""
import json
from datetime import datetime
import shutil
import struct
import subprocess
from unittest.mock import Mock

import pytest

from tools.eh800.device import apply_one, capture, device_info, verify_live
from tools.eh800.formats import CHANNELS, compare_otr, pack_week, records, trend, unpack_week
from tools.eh800.project import EXPECTED, Source, X, Y, export, identity, target, unique
from tools.eh800.reference import c_header

INFO = ("Device: OUMAN EH-800B  V3.1.3 \r\nSerial Number: TEST-A\r\n"
        "Actuator: TEST\r\nSerial Number: TEST-B\r\nKohde: \r\n")
WEEK = b"0,5,45:2\n\r6,22,0:0".ljust(400, b"\x00")


def sample_files():
    raw = bytearray(b"\x03\0")
    text = ["//objects.ini"]
    def num(i, name, value, low, high, tag=0x12):
        raw.extend(struct.pack("<HHhhh", i, tag, value, low, high))
        text.extend([f"[{name}]//{i}", f"value={value}", f"min_value={low}", f"max_value={high}"])
    num(388, "DUP", 0, 0, 0, 0x06)
    text.extend(["[LOCATION]//379", "value=omitted"])
    raw.extend(struct.pack("<HH", 379, 0x1022) + b"hidden".ljust(66, b"\0"))
    for i, v in zip(X, (-200, -125, 10, 90, 200)):
        num(i, EXPECTED[i], v, -500, 500)
    for i, v in zip(Y, (600, 510, 420, 330, 200)):
        num(i, EXPECTED[i], v, 0, 1000)
    num(54, EXPECTED[54], 100, 50, 950)
    num(55, EXPECTED[55], 760, 50, 950)
    num(60, EXPECTED[60], 1, 0, 1, 0x16)
    num(388, "DUP", 0, 0, 0, 0x1006)
    return bytes(raw), ("\r\n".join(text) + "\r\n").encode()


def log_data():
    def row(ts):
        return struct.pack("<I9h", ts, 10, 392, -9999, -9999, -9999, 0, 23, 0, 420)
    return struct.pack("<12H", 1, 2, 22, *CHANNELS) + row(120) + row(60)


def fixture():
    return Source(identity(INFO), records(*sample_files()), WEEK, trend(log_data()), None)


def test_layout_duplicates_signed_and_private_text():
    data, ini = sample_files()
    result = records(data, ini)
    assert result[0].pid == result[-1].pid == 388
    assert (result[1].offset, result[2].offset) == (12, 82)
    assert result[2].value == -200
    assert result[-1].tag == 0x1006
    assert "hidden" not in repr(result) and "omitted" not in repr(result)
    for bad in (data[:-1], data + b"\x1a", b"xx" + data[2:], data[:4] + b"\xff\xff" + data[6:]):
        with pytest.raises(ValueError):
            records(bad, ini)
    for bad in (ini[:-8], ini.replace(b"-200", b"-201"), ini.replace(b"//379", b"//380")):
        with pytest.raises(ValueError):
            records(data, bad)


def test_week_exact_order_and_padding():
    assert pack_week(unpack_week(WEEK)) == WEEK
    for data in (WEEK[:-1], WEEK+b"\x1a"*112, WEEK[:-1]+b"\x01", WEEK.replace(b"\n\r", b"\r\n")):
        with pytest.raises(ValueError):
            unpack_week(data)
    for events in ([], [[0, 24, 0, 2]], [[1, 1, 5, 1]], [[0, 1, True, 0]],
                   [[1, 1, 1, 2], [1, 1, 1, 0]], [[6, 9, 0, 2], [0, 9, 0, 2]],
                   [[0, 21, i, 2] for i in range(40)]):
        with pytest.raises(ValueError):
            pack_week(events)


def test_ring_uses_local_times_and_whole_percent():
    samples = trend(log_data())
    assert samples[0][0] == datetime(1970, 1, 1, 0, 1)
    data = (b"Date;Time;A;B;C;D;E;F;G;H;I;\r\n"
            b"1970-01-01;00:01:00;1,0;39,2;-999,9;-999,9;-999,9;0;23,0;0;42,0;\r\n")
    assert compare_otr(samples, data) == dict(matched=1, log_only=1, otr_only=0)
    with pytest.raises(ValueError, match="272"):
        compare_otr(samples, data.replace(b"23,0", b"2,3"))
    for bad in (log_data()[:-2], b"\x02"+log_data()[1:], log_data()+b"\0"):
        with pytest.raises(ValueError):
            trend(bad)


def check_pages(folder, fi, en, label_fi, label_en):
    for name, lang, label in ((fi, "fi", label_fi), (en, "en", label_en)):
        text = (folder / name).read_text("utf-8")
        assert f'<html lang="{lang}">' in text and label in text
        assert text.count("</script>") == 1 and "/*DATA*/null" not in text
        assert "TEST-A" not in text and "TEST-B" not in text
        assert "{{" not in text.replace("{{device|text}}", "")
        if shutil.which("node"):
            script = text.split("<script>")[1].split("</script>")[0]
            subprocess.run(["node", "--check"], input=script, text=True, check=True)


def test_export_private_and_strict(tmp_path):
    source = fixture()
    project = source.profile()
    assert target(project, 10) == 420
    assert target(project, 50) == 375
    assert target(project, -201) is None
    d = tmp_path / "work"
    report = export(source, d, project)
    assert report["changes"] == []
    assert (d / "L1_week.tpg").read_bytes() == WEEK
    assert "23,42.0,42.0" in (d / "replay.csv").read_text()
    check_pages(d, "EH-800B.html", "EH-800B.en.html", "Lämmityskäyrä", "Heating curve")
    assert "hidden" not in (d / "layout.json").read_text()
    with pytest.raises(FileExistsError):
        export(source, d, project)
    with pytest.raises(ValueError):
        json.loads('{"key":1,"key":2}', object_pairs_hook=unique)
    for bad in (dict(project, extra=0), dict(project, source="other"), dict(project, limits_dC=[0, 999]),
                dict(project, supply_dC=[600, 510, 421, 330, 200]),
                dict(project, supply_dC=[600, 510, 580, 330, 200]),
                dict(project, supply_dC=[900, 510, 420, 330, 200])):
        with pytest.raises(ValueError):
            source.build(bad)


def usb(src):
    dev = Mock()
    dev._command.return_value = INFO
    points = {r.pid: dict(id=r.pid, name=r.name, min=r.low, max=r.high, value=r.value)
              for r in src.rows if r.pid in EXPECTED}
    dev.get_property.side_effect = lambda pid: points[pid].copy()
    return dev, points


def test_read_only_and_late_status():
    src = fixture()
    device, _ = usb(src)
    device._command.side_effect = ["Bytes Transmitted.\r\nUnknown command", INFO]
    assert device_info(device) == INFO
    assert [a.args[0] for a in device._command.call_args_list] == ["DEVINFO", "DEVINFO"]
    device._command.side_effect = None
    verify_live(src, device)
    assert {m[0] for m in device.method_calls} == {"_command", "get_property"}
    assert {a.args[0] for a in device.get_property.call_args_list} == EXPECTED.keys()


def test_capture_rejects_bad_listing_before_transfer(tmp_path):
    device = Mock()
    device._command.side_effect = [INFO, "01.01.2000 12:00 objects.dat 1024\r\n"]
    with pytest.raises(ValueError, match="objects.dat"):
        capture(device, tmp_path / "private")
    device.download_from_device.assert_not_called()


def test_one_confirmed_change():
    src = fixture()
    project = src.profile()
    project["supply_dC"][2] = 430
    dev, _ = usb(src)
    service = Mock()
    service._write_property.return_value = dict(result="ok", name=EXPECTED[71], readback=430, min=0, max=1000)
    assert apply_one(src, project, "71:420:430", service, dev)["id"] == 71
    service._write_property.assert_called_once_with(dev, dict(kind="property", name=EXPECTED[71],
                                                   id_prop=71, min=0, max=1000, previous=420, written=430))


@pytest.mark.parametrize("reason", ["week", "multiple", "none", "firmware", "serial", "confirm",
                                    "changed", "different_name", "limit", "missing", "stale", "wrong_readback"])
def test_writes_fail_closed(reason):
    src = fixture()
    d = src.profile()
    d["supply_dC"][2] = 430
    dev, points = usb(src)
    s = Mock()
    confirm = "71:420:430"
    if reason == "week":
        d["week"][0][2] = 0
    elif reason == "multiple":
        d["supply_dC"][1] = 500
    elif reason == "none":
        d = src.profile()
    elif reason == "firmware":
        dev._command.return_value = INFO.replace("3.1.3", "3.1.4")
    elif reason == "serial":
        dev._command.return_value = INFO.replace("TEST-B", "OTHER")
    elif reason == "confirm":
        confirm = "71:420:440"
    elif reason == "changed":
        points[68]["value"] += 1
    elif reason == "different_name":
        points[71]["name"] = "OTHER"
    elif reason == "limit":
        points[55]["value"] -= 10
    elif reason == "missing":
        s._write_property.side_effect = OSError("no reply")
    elif reason == "stale":
        dev.get_property.side_effect = lambda pid: dict(points[pid], value=410) if (
            dev.get_property.call_count > 13) else points[pid]
    else:
        s._write_property.return_value = {"result": "mismatch"}
    with pytest.raises((ValueError, OSError)):
        apply_one(src, d, confirm, s, dev)
    assert s._write_property.call_count == int(reason in ("missing", "wrong_readback"))


@pytest.mark.skipif(not shutil.which("cc"), reason="no C compiler installed")
def test_portable_reference(tmp_path):
    code = c_header(fixture().profile()) + """
int main(void) {
    return !(l1_base_target(10) == 420 && l1_base_target(50) == 375 &&
             l1_base_target(201) == -1 && l1_week_code(344) == 0 &&
             l1_week_code(345) == 2 && l1_week_code(10080) == -1);
}
"""
    executable = tmp_path / "reference"
    subprocess.run(["cc", "-x", "c", "-std=c99", "-Wall", "-Wextra", "-Werror", "-o", str(executable), "-"],
                   input=code, text=True, check=True)
    subprocess.run([executable], check=True)


def test_ehft_packed_bits_cross_byte_boundaries():
    from tools.eh800.formats import smallfont
    data = b"EHFT\x01\x09\x0b" + struct.pack("<HHH", 1, 65, 13)
    data += bytes([2, 11, 0, 0, 0, 0, 0b11000110, 0b00110011, 0b00110000])
    table, tail = smallfont(data + b"trailing")
    assert table["A"] == ["11", "00", "01", "10", "00", "11", "00", "11", "00", "11", "00"]
    assert tail == b"trailing"
    with pytest.raises(ValueError):
        smallfont(data[:-1])


def test_storage_prediction_is_a_file_offset(tmp_path):
    src = fixture()
    project = src.profile()
    project["supply_dC"][2] = 430
    report = export(src, tmp_path / "work", project)
    word, = report["predicted_dat_words"]
    offset = word["offset"]
    assert sample_files()[0][offset:offset+2].hex() == word["before_le"] == "a401"
    assert word["after_le"] == "ae01"
    assert not list(tmp_path.rglob("objects.dat"))


def test_capture_including_late_status(tmp_path, monkeypatch):
    from tools.eh800 import device
    monkeypatch.setattr(device.time, "sleep", lambda wait: None)
    data, ini = sample_files()
    files = {"objects.dat": data, "objects.ini": ini, "L1_week.tpg": WEEK, "trend.log": log_data()}
    sizes = {k: len(v) if k != "objects.ini" else 0 for k, v in files.items()}
    monkeypatch.setattr(device, "SIZES", sizes)
    listing = "".join(f"30.12.2026 10:00\t{k}   \t{v}\r\n" for k, v in sizes.items())
    dev = Mock()
    dev._command.side_effect = [INFO, listing, "128 Bytes Transmitted.", INFO]
    dev.download_from_device.side_effect = lambda name, retries: files[name] + b"\x1a" * (-len(files[name]) % 128)
    src = capture(dev, tmp_path / "input")
    assert src.profile() == fixture().profile()
    assert [a.args[0] for a in dev._command.call_args_list] == ["DEVINFO", "LIST", "DEVINFO", "DEVINFO"]
    assert [a.args[0] for a in dev.download_from_device.call_args_list] == list(files)
    dev._command.side_effect = [INFO, listing, INFO.replace("TEST-B", "OTHER")]
    with pytest.raises(ValueError, match="changed"):
        capture(dev, tmp_path / "mixed")
    assert not (tmp_path / "mixed" / "DEVINFO.txt").exists()


def example_icon():
    header = bytearray(54)
    header[:2] = b"B2"
    struct.pack_into("<I", header, 2, 118)
    struct.pack_into("<IIIIHH", header, 10, 54, 40, 16, 16, 1, 2)
    return bytes(header) + bytes([0xe4]) * 64


def test_display_editor_only_uses_known_local_files(tmp_path):
    from tools.eh800.display import build_display
    (tmp_path / "settings.bmp").write_bytes(example_icon())
    (tmp_path / "other.bmp").write_text("private!")
    (tmp_path / "objects.ini").write_text("private!")
    (tmp_path / "suomi.edt").write_text("private!")
    (tmp_path / "english.lng").write_text("8|Panel</script><script>1{{device|text}}\n8|Display\nbad data\n", "utf-8-sig")
    out = tmp_path / "screen"
    assert build_display(tmp_path, out) == {
        "images": 1, "glyphs": 0, "languages": ["english"], "text_ids": 1, "irregular_rows": 2}
    body = (out / "Nayttoeditori.html").read_text("utf-8")
    assert "private!" not in body and "Panel</script>" not in body
    assert "settings.bmp" in body and "/*DATA*/null" not in body
    check_pages(out, "Nayttoeditori.html", "Display.html", "Näyttöeditori", "Display editor")
    for filename in ("Nayttoeditori.html", "Display.html"):
        assert "{{device|text}}" in (out / filename).read_text("utf-8")
    with pytest.raises(FileExistsError):
        build_display(tmp_path, out)


def test_wrong_panel_or_padded_export_stops_before_generation(tmp_path):
    from tools.eh800.display import build_display, display_image
    with pytest.raises(ValueError):
        build_display(tmp_path, tmp_path / "result")
    for name, blob in [("start.bmp", example_icon()), ("ea2.bmp", example_icon() + b"\x1a" * 10)]:
        with pytest.raises(ValueError, match="B2 layout"):
            display_image(name, blob)


def test_font_flag_words_and_language_ambiguity(tmp_path):
    from tools.eh800.display import languages, font_map
    data = b"EHFT\x01\x09\x0b" + struct.pack("<HHH", 1, 65, 13)
    data += bytes([2, 11, 2, 0, 0x37, 0, 0, 0, 0])
    font = font_map(data + b"\0\0")
    assert font["flags"]["A"] == (2, 0x37)
    assert font["tail_repeated"] and font["tail_size"] == 2
    (tmp_path / "svenska.lng").write_text("55|Två\n55|Tre\n52Oops\n", "utf-8-sig")
    (tmp_path / "eesti.lng").write_text("55|Kaks\n", "utf-8")
    result = languages(tmp_path)
    assert result["table"] == {55: {"svenska": ["Två", "Tre"], "eesti": ["Kaks"]}}
    assert [entry[2] for entry in result["issues"]] == ["duplicate", "syntax"]


def tuned_sample(d=0):
    from tools.eh800.formats import Record
    from tools.eh800.pi import TUNING
    src = fixture()
    for pid, val in zip(TUNING, [250, 50, d]):
        src.rows.append(Record(0, pid, 6, TUNING[pid], val, 0, 600))
    return src


def test_pi_replay_roundtrip_and_c99(tmp_path):
    from tools.eh800.pi import export_pi, read_trace, replay_pi
    src = tuned_sample()
    rows = [[0, 50, 45, 37, 37], [25, 50, 45, 38, 38], [50, 50, 50, 36, 36.5]]
    series, summary = replay_pi(src, rows)
    # First interval +1% integral. Second interval -2% proportional and +0.5% integral.
    assert [r[5] for r in series] == [37, 38, 36.5]
    assert summary["position_mae_pp"] == 0
    out = tmp_path / "trace"
    assert export_pi(src, rows, out) == summary
    assert read_trace(out / "samples.csv") == rows
    check_pages(out, "Vertailu.html", "Valve.html", "Menovesi ja venttiilin asento", "Supply temperature and valve position")
    if shutil.which("cc"):
        source = '#include "eh800_pi.h"\nint main(void) {return l1_pi_estimate(38,5,0,25) != 36.5;}\n'
        executable = out / "pi"
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", out,
                        "-o", executable, "-x", "c", "-"], input=source, text=True, check=True)
        subprocess.run([executable], check=True)


def test_pi_rejects_missing_or_unsuitable_samples(tmp_path):
    from tools.eh800.pi import read_trace, replay_pi
    base = [0, 45, 45, 30, 30]
    for next_row in [base, [100, 45, 45, 30, 30], [10, 45, 45, 101, 30], [10, 45, -999, 30, 30],
                     [10, 45, 45, 30, float("nan")], [3, 10]]:
        with pytest.raises(ValueError):
            replay_pi(tuned_sample(), [base, next_row])
    for src in [fixture(), tuned_sample(5)]:
        with pytest.raises(ValueError, match="tuning|D time"):
            replay_pi(src, [base, [10, 46, 45, 30, 30]])
    path = tmp_path / "other.csv"
    path.write_text("wrong header\n")
    with pytest.raises(ValueError, match="column"):
        read_trace(path)


def test_pi_observation_read_only_and_tuning_check(monkeypatch, capsys):
    from tools.eh800 import pi
    src = tuned_sample()
    device, _ = usb(src)
    points = {r.pid: dict(id=r.pid, name=r.name, value=r.value) for r in src.rows if r.pid in pi.TUNING}
    device.get_property.side_effect = lambda pid: points[pid]
    measurements = [(45, "C")] * 28
    measurements[8], measurements[14], measurements[15] = (46, "C"), (24, "%"), (24.3, "%")
    device.measurements.return_value = measurements
    clock = Mock()
    clock.monotonic.side_effect = [0, 0, 1, 10]
    monkeypatch.setattr(pi, "time", clock)
    assert pi.observe(src, device, 2) == [[0, 45, 46, 24, 24.3], [10, 45, 46, 24, 24.3]]
    assert "TEST-A" not in capsys.readouterr().out
    assert {m[0] for m in device.method_calls} == {"_command", "get_property", "measurements"}
    assert {m.args[0] for m in device._command.call_args_list} == {"DEVINFO"}
    points[56]["value"] = 100
    with pytest.raises(ValueError, match="Tuning"):
        pi.observe(src, device, 2)


def test_verify_rebuilds_font_ring_and_language_rows():
    from tools.eh800.verify import encode_font, encode_ring, translations
    data = b"EHFT\x01\x09\x0b" + struct.pack("<HHH", 1, 65, 13)
    data += bytes([2, 11, 2, 0, 0x37, 0, 0b11000110, 0b00110011, 0b00110000])
    assert encode_font(data + data[-4:]) == data + data[-4:]
    with pytest.raises(ValueError, match="trailer"):
        encode_font(data + b"bad")
    assert encode_ring(log_data()) == log_data()
    table = "55|Två\r\n55|Tre\r\n52Oops\r\n".encode("utf-8-sig")
    assert translations(table) == (table, 1)
    custom = b"123|Name\r\n".ljust(128, b"\x1a")
    assert translations(custom, custom=True) == (custom, 0)


def test_verify_complete_synthetic_export_omits_contents(tmp_path):
    from tools.eh800.display import IMAGES, LANGUAGES
    from tools.eh800.formats import TEXT_IDS
    from tools.eh800.verify import check_folder
    binary = bytearray(b"\x03\0")
    lines = ["//objects.ini"]
    for pid in sorted(TEXT_IDS):
        binary.extend(struct.pack("<HH", pid, 0x1022) + b"opaque-test".ljust(66, b"\0"))
        lines.extend([f"[T]//{pid}", "value=redacted-sample"])
    for pid in range(500, 770):
        binary.extend(struct.pack("<HHhhh", pid, 0x12, -125, -400, 400))
        lines.extend([f"[N]//{pid}", "value=-125", "min_value=-400", "max_value=400"])
    (tmp_path / "objects.dat").write_bytes(binary)
    (tmp_path / "objects.ini").write_bytes(("\r\n".join(lines)+"\r\n").encode())
    for name, (w, h) in IMAGES.items():
        frame = bytearray(example_icon()[:54] + bytes(h*((w+3)//4)))
        struct.pack_into("<I", frame, 2, len(frame))
        struct.pack_into("<II", frame, 18, w, h)
        (tmp_path / name).write_bytes(frame)
    font = b"EHFT\x01\x09\x0b" + struct.pack("<HHH", 1, 65, 13)
    (tmp_path / "smallfont.ehf").write_bytes(font + bytes([2, 11, 2, 0, 0x37, 0, 16, 0, 0]))
    for lang in LANGUAGES:
        (tmp_path / (lang+".lng")).write_bytes("1|Ä\r\n".encode("utf-8-sig"))
    (tmp_path / "suomi.edt").write_bytes(b"1|Test\r\n".ljust(128, b"\x1a"))
    (tmp_path / "L1_week.tpg").write_bytes(WEEK)
    (tmp_path / "L1_cndr.tpg").write_bytes(b"\xff" + bytes(399))
    (tmp_path / "trend.log").write_bytes(log_data())
    otr = ("Date;Time;" + "X;" * 9 + "\r\n1970-01-01;00:01:00;1,0;39,2;"
           "-999,9;-999,9;-999,9;0,0;23,0;0,0;42,0;\r\n")
    (tmp_path / "trend.otr").write_bytes(otr.encode())
    (tmp_path / "Service.ini").write_bytes(b"[Service]\r\nkeylog=0\r\n")
    (tmp_path / "error.log").write_bytes(b"200001011215 001\r\n")
    result = check_folder(tmp_path)
    assert result["matching_files"] == 33
    assert all(x["match"] for x in result["files"])
    assert "opaque-test" not in json.dumps(result) and "redacted-sample" not in json.dumps(result)
    (tmp_path / "L1_cndr.tpg").write_bytes(bytes(400))
    with pytest.raises(ValueError, match="L1_cndr"):
        check_folder(tmp_path)
