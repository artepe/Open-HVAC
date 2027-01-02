"""Integration tests for the standalone read-only recorder and offline exports."""
from contextlib import closing
import csv
from io import StringIO
import os
import sqlite3
from unittest.mock import Mock, patch

import pytest

from tools.logger import Point, Sample, with_differences
from tools.logger import record
from tools.logger.__main__ import main
from tools.logger.history import database, export_csv, history, save


def test_differences_require_two_matching_temperatures_in_the_same_poll():
    original = {
        "l1_supply": Point(38.1, "°C"), "l1_target": Point(39.2, "°C"),
        "l1_room_target": Point(21, "°C"),
        "dhw_supply": Point(55, "°C"), "dhw_return": Point(None, "°C", "zero_ambiguous"),
        "l2_supply": Point(33, "°C"), "l2_target": Point(12, "%"),
        "tank_top": Point(51, "°C"), "tank_bottom": Point(45, "°C"),
    }
    result = with_differences(original)
    assert result["l1_deviation"] == Point(-1.1, "K", "derived")
    assert result["tank_delta"] == Point(6, "K", "derived")
    assert result["dhw_delta"] == result["l2_deviation"] == Point(None, "K", "missing_input")
    assert "dhw_delta" not in original
    assert "l1_deviation" not in with_differences({"l1_supply": original["l1_supply"]})
    with pytest.raises(ValueError):
        Point(float("nan"))


def test_storage_order_isolation_and_retention(tmp_path):
    path = tmp_path / "history.sqlite"
    points = {"supply": Point(0, "°C"), "empty": Point(None, "°C", "sensor_fault_marker")}
    first, second = Sample(100, "eh203", points), Sample(100, "eh203", {}, "connection_failed")
    with database(path, "eh203") as db:
        save(db, [first, second])
        with database(path) as reader:
            assert list(history(reader)) == [first, second]
            with pytest.raises(sqlite3.OperationalError):
                reader.execute("DELETE FROM polls")
    with pytest.raises(ValueError), database(path, "eh800"):
        pass
    with database(path, "eh203") as db:
        save(db, [Sample(86_400_100, "eh203", points)], keep_days=1)
        assert len(list(history(db))) == 3
        save(db, [Sample(86_400_101, "eh203", points)], keep_days=1)
        assert len(list(history(db))) == 2
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 4
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0


def test_mixed_profiles_reject_the_whole_batch(tmp_path):
    with database(tmp_path / "device.sqlite", "eh203") as db:
        points = {"supply": Point(25, "°C")}
        with pytest.raises(ValueError, match="profiles"):
            save(db, [Sample(1, "eh203", points), Sample(2, "eh800", points)])
        assert not list(history(db))


def test_unrelated_database_is_left_alone(tmp_path):
    path = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    before = path.read_bytes()
    with pytest.raises(sqlite3.Error), database(path, "eh203"):
        pass
    assert path.read_bytes() == before


def run_polls(db, count, wait=lambda _: None):
    stop = Mock()
    stop.is_set.return_value = False
    stop.wait.side_effect = wait
    return record.collect(db, "eh203", "fixture", interval=60, count=count, keep_days=None, stop=stop)


def test_disconnect_recovery_never_reuses_previous_values(tmp_path, capsys):
    values = [{"supply": Point(24)}, OSError("private"), ValueError("private"), {"supply": Point(27)}]
    with database(tmp_path / "test.sqlite", "eh203") as db, patch.object(
            record, "read", side_effect=values), patch.object(record, "now_ms", side_effect=range(4)):
        assert run_polls(db, 4) == 1
        rows = list(history(db))
    assert [s.error for s in rows] == ["", "connection_failed", "invalid_response", ""]
    assert [s.points for s in rows] == [values[0], {}, {}, values[-1]]
    assert "private" not in capsys.readouterr().err
    out = StringIO()
    export_csv(rows, out)
    csv_rows = list(csv.DictReader(StringIO(out.getvalue())))
    assert [r["value"] for r in csv_rows] == ["24.0", "", "", "27.0"]
    assert csv_rows[1]["error"] == "connection_failed"


def test_real_database_lock_recovery_and_bounded_backpressure(tmp_path, monkeypatch, capsys):
    path = tmp_path / "locked.sqlite"
    monkeypatch.setattr(record, "BUFFER_LIMIT", 2)
    with database(path, "eh203", timeout=0) as db, closing(sqlite3.connect(path)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        waits = []

        def release_after_full_queue(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                lock.rollback()
            assert len(waits) <= 4

        with patch.object(record, "read", return_value={"t": Point(42)}) as read, patch.object(
                record, "now_ms", side_effect=[11, 22, 33, 44]):
            assert run_polls(db, 3, release_after_full_queue) == 0
            assert read.call_count == 3
        rows = list(history(db))
        assert [s.at for s in rows] == [11, 22, 33, 44]
        assert [s.error for s in rows] == ["", "", "storage_paused", ""]
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 3
    assert "Pausing reads" in capsys.readouterr().err


def test_storage_failure_is_not_reported_as_success(tmp_path):
    with database(tmp_path / "locked.sqlite", "eh203") as db, patch.object(
            record, "read", return_value={"t": Point(1)}), patch.object(
            record, "save", side_effect=sqlite3.OperationalError):
        with pytest.raises(OSError, match="persist 1"):
            run_polls(db, 1)
        assert not list(history(db))


def test_demo_csv_utc_window_and_private_report(tmp_path):
    db = str(tmp_path / "demo.sqlite")
    csv_path = tmp_path / "history.csv"
    report = tmp_path / "history.html"
    with patch.object(record, "read") as read:
        assert main(["demo", "--db", db]) == 0
        with pytest.raises(SystemExit):
            main(["demo", "--db", db])
        assert main(["report", "--db", db, "--out", str(report)]) == 0
        assert "Simulated data" in report.read_text(encoding="utf-8")
        args = ["csv", "--db", db, "--out", str(csv_path),
                "--since", "2026-01-01T02:00:00+02:00", "--until", "2026-01-01T00:05:00Z"]
        assert main(args) == 0
        rows = list(csv.DictReader(csv_path.read_text(encoding="utf-8").splitlines()))
        assert len(rows) == 5
        assert {r["time_utc"] for r in rows} == {"2026-01-01T00:00:00.000+00:00"}
        with pytest.raises(SystemExit):
            main(args)
        with pytest.raises(SystemExit):
            main(args[:-1] + ["2026-01-01T00:00:00"])
        read.assert_not_called()
    if os.name == "posix":
        assert not (report.stat().st_mode | csv_path.stat().st_mode) & 0o077


def test_csv_submillisecond_bounds_preserve_the_half_open_window(tmp_path):
    db = str(tmp_path / "demo.sqlite")
    output = tmp_path / "window.csv"
    assert main(["demo", "--db", db]) == 0
    assert main(["csv", "--db", db, "--out", str(output),
                 "--since", "2026-01-01T00:00:00.000500Z",
                 "--until", "2026-01-01T00:05:00.000500Z"]) == 0
    rows = csv.DictReader(output.read_text(encoding="utf-8").splitlines())
    assert {row["time_utc"] for row in rows} == {"2026-01-01T00:05:00.000+00:00"}


def test_live_cli_requires_local_port_and_does_not_contact_demo_database(tmp_path):
    path = tmp_path / "test.sqlite"
    args = ["record", "--db", str(path), "--model", "eh203", "--count", "1", "--port"]
    with patch.object(record, "read", return_value={"t": Point(22)}) as read:
        for extra in (["auto"], ["socket://test"], ["fixture", "--interval", "1"], ["fixture", "--count", "0"]):
            with pytest.raises(SystemExit):
                main(args + extra)
        assert not path.exists()
        assert main(["demo", "--db", str(path)]) == 0
        with pytest.raises(SystemExit):
            main(args + ["fixture"])
        read.assert_not_called()
        args[2] = str(tmp_path / "live.sqlite")
        assert main(args + ["fixture"]) == 0
        read.assert_called_once_with("eh203", "fixture")
