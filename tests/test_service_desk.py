"""Exercise offline adapters, redaction, single-file assembly and the release payload."""
from datetime import datetime, timedelta, timezone
import io
import json
import subprocess
import sys
import zipfile

import pytest

from tools.daikin.__main__ import demo, record
from tools.fidelix import ALARM_HEADER
from tools.release.build_releases import build, source_bytes, tracked
from tools.release.desk import page
from tools.service_desk import HISTORY_LIMIT, daikin, fidelix, thermia
from tools.service_desk.__main__ import main
from tools.service_desk.example import sample_visit


def recording():
    stream = io.StringIO()
    record(demo(), stream, "private input")
    return stream.getvalue()


def scan(raw="ff85", value=-1.23, version="12"):
    return io.StringIO(json.dumps({
        "map": version, "readings": [{"fc": 4, "address": 13, "name": "private label",
                                      "value": value, "status": "ok", "raw": raw}],
    }))


def test_daikin_separates_active_from_intermediate_alarms():
    view = daikin(io.StringIO(recording()))
    assert view["access"] == "monitor"
    active = [p for p in view["points"] if p.get("alert")]
    assert len(active) == 1 and "flow" in active[0]["name"].lower()
    seen = [p for p in view["points"] if "Seen in recording" in p["name"]]
    assert len(seen) == 3 and sum(not p["value"] for p in seen) == 2
    assert len(view["points"][0]["samples"]) == 5
    assert view["points"][0]["samples"][0]["t"] == 0
    assert "private" not in json.dumps(view) and "2026-" not in json.dumps(view)
    history = view["recording"]
    assert history["scans"] == 5 and history["elapsed"] == 20000
    assert history["distinct"] == 3 and history["intermediate"] == 2
    assert (history["initial"], history["appeared"], history["cleared"], history["final"]) == (0, 3, 2, 1)
    assert [(event["t"], event["state"]) for event in history["events"]] == [
        (10000, "appeared"), (10000, "appeared"), (15000, "cleared"), (15000, "cleared"),
        (20000, "appeared"),
    ]
    pressure = next(p for p in view["points"] if p["key"] == "unit_dp_kPa")
    assert pressure["before"] == 39 and pressure["value"] == 0


def test_recording_uses_words_not_supplied_labels_and_does_not_invent_baselines():
    stamp, _, words = next(demo())
    words.pop(153)
    words.pop(157)
    words[299] = 2048
    stream = io.StringIO()
    record([(stamp, stamp, words)], stream, "private source", verbose=False)
    text = stream.getvalue().replace("Water flow loss", "private annotation")
    view = daikin(io.StringIO(text))
    assert "private" not in json.dumps(view)
    assert view["recording"]["appeared"] == view["recording"]["cleared"] == 0
    assert view["recording"]["initial"] == view["recording"]["final"] == 1
    assert view["recording"]["events"] == [
        {"scan": 1, "t": 0, "state": "initial", "label": "Unit Water flow loss [299.11]"},
    ]
    assert all("before" not in p and p["key"] != "pump_pct" for p in view["points"])
    with pytest.raises(ValueError, match="pump"):
        daikin(io.StringIO(recording().replace("pump_pct", "not_pump_pct")))


def test_repeated_alarms_keep_whole_recording_counts_after_history_rolls_over():
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
    words = next(demo())[2]
    stream = io.StringIO()
    length = HISTORY_LIMIT * 2 + 1

    def samples():
        for i in range(length):
            stamp = (origin + timedelta(seconds=i)).isoformat()
            yield stamp, stamp, {**words, 296: 1 << 6 if i % 2 else 0}

    record(samples(), stream, "test", verbose=False)
    stream.seek(0)
    view = daikin(stream)
    history = view["recording"]
    assert len(history["events"]) == len(view["points"][0]["samples"]) == HISTORY_LIMIT
    assert history["distinct"] == history["intermediate"] == 1
    assert history["appeared"] == history["cleared"] == HISTORY_LIMIT
    assert history["events"][-1] == {
        "t": 1000 * (length - 1), "state": "cleared", "scan": length, "label": "Unit Unknown [296.6]",
    }


def test_thermia_refuses_ambiguous_documents_and_invalid_alarm_bits():
    duplicate = scan().getvalue().replace('"map":', '"map": "14", "map":')
    with pytest.raises(ValueError, match="Duplicate field"):
        thermia(scan(), io.StringIO(duplicate))
    failed = scan().getvalue().replace('"ok"', '"timeout"')
    with pytest.raises(ValueError, match="failed read"):
        thermia(scan(), io.StringIO(failed))
    malformed = {"fc": 2, "address": 9, "status": "ok", "raw": "0002", "value": 2}
    with pytest.raises(ValueError, match="bit"):
        thermia(scan(), io.StringIO(json.dumps({"map": "12", "readings": [malformed]})))


@pytest.mark.parametrize("old,new", [("private input", "another source"), ("42.5", "nan"),
                                      ("00:00:00+", "00:01:00+")])
def test_daikin_refuses_mixed_or_invalid_input(old, new):
    with pytest.raises(ValueError):
        daikin(io.StringIO(recording().replace(old, new, 1)))


def test_thermia_uses_known_units_names_and_signed_scale():
    view = thermia(scan(), scan("00de", 2.22))
    point, = view["points"]
    assert point["before"] == -1.23 and point["value"] == 2.22
    assert "private" not in json.dumps(view)
    with pytest.raises(ValueError):
        thermia(scan(), scan(value=13))
    with pytest.raises(ValueError):
        thermia(scan(), scan(version="14"))


def test_fidelix_preserves_independent_counts_without_labels():
    alarms = io.StringIO(";".join(ALARM_HEADER) + "\n"
                         "private;01.01.2000 12:00:00;X;;Hälytys;Auto;Kuitattu;;;\n"
                         "private;01.01.2000 12:00:00;Y;;Normaali;Auto;Kuittaamatta;;;\n")
    view = fidelix(alarms=alarms)
    data = {p["key"]: p for p in view["points"]}
    assert data["active"]["alert"] and data["ack"]["pending"]
    assert data["normal"]["value"] == data["both"]["value"] == 1
    assert "private" not in json.dumps(view)
    with pytest.raises(ValueError):
        fidelix(io.StringIO(";".join(ALARM_HEADER) + "\n"))


def test_page_embeds_only_local_scripts_and_escapes_data(tmp_path):
    html = page(source_bytes, [{"title": "</script><img src=x>"}])
    assert b"<script src=" not in html and b"</script><img" not in html
    assert b'mode="saved"' in html and b"structuredClone(devices)" not in html
    out = tmp_path / "demo.html"
    main(["--demo", "--out", str(out)])
    assert out.read_bytes() == page(source_bytes)
    with pytest.raises(SystemExit):
        main(["--demo", "--out", str(out)])
    with pytest.raises(SystemExit):
        main(["--demo", "--daikin", "a.csv", "--out", str(out)])
    assert out.read_bytes() == page(source_bytes)


def test_packaged_viewer_can_create_a_report_with_no_install(tmp_path):
    archive = build("service-desk", tmp_path, tracked())
    with zipfile.ZipFile(archive) as z:
        z.extractall(tmp_path)
    root = tmp_path / archive.stem
    assert (root / "Service-Desk.html").read_bytes() == page(source_bytes)
    assert not list(root.rglob("*.csv"))
    data = tmp_path / "unit.ewye.csv"
    data.write_text(recording())
    report = tmp_path / "private.html"
    subprocess.run([sys.executable, "-S", "-m", "tools.service_desk", "--out", str(report),
                    "--daikin", str(data)], cwd=root, check=True)
    assert report.read_bytes() == page(source_bytes, [daikin(io.StringIO(recording()))])
    sample = tmp_path / "example.html"
    subprocess.run([sys.executable, "-S", "-m", "tools.service_desk", "--example", "--out", str(sample)],
                   cwd=root, check=True)
    devices = sample_visit()
    assert [d["profile"] for d in devices] == ["daikin", "thermia", "fidelix"]
    assert all(d["simulated"] and d["access"] == "monitor" for d in devices)
    assert sample.read_bytes() == page(source_bytes, devices)
    assert b"2026-01-01" not in sample.read_bytes()
    for inputs in (["--demo"], ["--alarms", "missing.csv"]):
        with pytest.raises(SystemExit):
            main(["--example", *inputs, "--out", str(tmp_path / "mixed.html")])
    assert not (tmp_path / "mixed.html").exists()
