"""Fictional operator lists and IEC return codes. No controller required."""

import io
import json

import pytest

from tools.fidelix import alarm_state, read_alarms, read_measurements
from tools.fidelix.__main__ import main

ALARMS = (
    "Asema;Listan lukuaika (EET);Pistetunnus;Säätimen selite;Tila;Ohjaustapa;"
    "Kuittaustila;Ryhmä;Pisteen aikaleima;Prioriteetti\r\n"
)
LOADED = "Sample;01.01.2000 12:00:00;"
ACTIVE = LOADED + 'X;"Hidden; description";Hälytys;Auto;Kuitattu;A;old;0\r\n'
NORMAL = LOADED + "Y;;Normaali;Ohjelma;Kuittaamatta;B;old;0\r\n"
MEASUREMENTS = "pistetunnus;selite;2000-01-01 11:00:00 EET;2000-01-01 12:00:00 EET\n"


def test_activity_and_acknowledgement_are_independent():
    rows = (ACTIVE + NORMAL +
            LOADED + "Z;;Hälytys;Käsi;Kuittaamatta;;;\n" +
            LOADED + "W;;Normaalitila;Auto;Kuitattu;;;\n")
    assert read_alarms(io.StringIO("\ufeff" + ALARMS + rows)) == {
        "rows": 4, "active": 2, "unacknowledged": 2,
        "active_acknowledged": 1, "active_unacknowledged": 1,
        "normal_acknowledged": 1, "normal_unacknowledged": 1,
    }
    summer = read_alarms(io.StringIO(ALARMS.replace("EET", "EEST") + ACTIVE))
    assert summer["active"] == 1 and summer["unacknowledged"] == 0


@pytest.mark.parametrize("data", [
    "", ALARMS, ALARMS + ACTIVE + ACTIVE, ALARMS + ACTIVE.replace(";X;", ";;"),
    ALARMS + ACTIVE + NORMAL.replace("Sample", "Other"),
    ALARMS + ACTIVE + NORMAL.replace("12:00", "12:01"),
    ALARMS + ACTIVE.replace("Kuitattu", "?"), ALARMS + ACTIVE.replace("Hälytys", "?"),
    ALARMS + ACTIVE.replace("Auto", "?"), ALARMS + ACTIVE.replace("01.01.", "32.01."),
    ALARMS + "wrong;number;of;fields", ALARMS.replace("Tila", "?") + ACTIVE,
])
def test_bad_lists_cannot_look_clear(data):
    with pytest.raises(ValueError):
        read_alarms(io.StringIO(data))


def test_measurement_precision_and_modes():
    rows = ('X;"Label; comment";-7,50 °C Ohjelma;-7.5 °C Käsi\n'
            'Y;;9007199254740992 Auto;9007199254740993 Auto\n'
            'Z;;0,5 m³ Auto;0,50 m³ Auto\n')
    assert read_measurements(io.StringIO("\ufeff" + MEASUREMENTS + rows)) == {
        "rows": 3, "values_changed": 1, "modes_changed": 1,
    }


@pytest.mark.parametrize("data", [
    MEASUREMENTS, MEASUREMENTS + "X;;1 Auto;1 Auto\nX;;1 Auto;1 Auto",
    MEASUREMENTS + "X;;1 Pa Auto;1 °C Auto", MEASUREMENTS + "X;;1 Pa Auto;1 Auto",
    MEASUREMENTS + "X;;NaN Auto;1 Auto", MEASUREMENTS + "X;;1 Auto;1 unknown",
    MEASUREMENTS.replace("11:00", "12:00") + "X;;1 Auto;1 Auto",
    MEASUREMENTS.replace("12:00:00 EET", "12:00:00 EEST") + "X;;1 Auto;1 Auto",
])
def test_reject_incomparable_measurements(data):
    with pytest.raises(ValueError):
        read_measurements(io.StringIO(data))


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("code,mode", [(0, "auto"), (1, "program"), (2, "manual")])
def test_iec_codes_need_an_independent_alarm_flag(active, code, mode):
    for extra in (0, 10):
        assert alarm_state(active, code + extra) == {
            "active": active, "mode": mode, "acknowledged": extra == 0,
        }


@pytest.mark.parametrize("bad", [-9999, -1, 3, 13, True, 0.0, None])
def test_unknown_state_never_means_acknowledged(bad):
    assert alarm_state(False, bad) is None
    assert alarm_state(None, 0) is None


def test_private_fields_never_reach_output(tmp_path, capsys):
    alarm_file = tmp_path / "private.csv"
    measurement_file = tmp_path / "second.csv"
    alarm_file.write_text(ALARMS + ACTIVE, encoding="utf-8-sig")
    measurement_file.write_text(MEASUREMENTS + "Z;private;42.9 °C Auto;45 °C Auto", encoding="utf-8")
    main(["--alarms", str(alarm_file), "--measurements", str(measurement_file)])
    output = capsys.readouterr()
    assert not output.err
    assert json.loads(output.out) == {
        "alarms": read_alarms(io.StringIO(ALARMS + ACTIVE)),
        "measurements": {"rows": 1, "values_changed": 1, "modes_changed": 0},
    }
    assert not any(token in output.out for token in ("Sample", "2000", "Hidden", "private", "42.9", "X"))


@pytest.mark.parametrize("data", [None, b"\xff", b'"private', MEASUREMENTS.replace("2000", "private").encode()])
def test_errors_are_private_even_with_partial_input(tmp_path, capsys, data):
    path = tmp_path / "private.csv"
    if data is not None:
        path.write_bytes(data)
    valid = tmp_path / "valid.csv"
    valid.write_text(ALARMS + ACTIVE, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["--alarms", str(valid), "--measurements", str(path)])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    assert "private" not in output.err and str(tmp_path) not in output.err


def test_demo_is_separate_from_user_input(capsys):
    main(["--demo"])
    summary = json.loads(capsys.readouterr().out)
    assert summary["alarms"]["normal_unacknowledged"] == 1
    assert summary["measurements"]["modes_changed"] == 1
    for args in ([], ["--demo", "--alarms", "private.csv"]):
        with pytest.raises(SystemExit):
            main(args)
        assert "private" not in capsys.readouterr().err
