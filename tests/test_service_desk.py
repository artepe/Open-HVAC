"""Exercise offline adapters, redaction, single-file assembly and the release payload."""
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
from tools.service_desk import daikin, fidelix, thermia
from tools.service_desk.__main__ import main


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
