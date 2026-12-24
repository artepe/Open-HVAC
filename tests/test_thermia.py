"""Thermia recorder and settings against a simulated pump. No hardware needed."""
import csv
import itertools
import json
import socket
import struct
import threading
import time

import pytest

from tools.thermia import recorder, writer
from tools.thermia.__main__ import main
from tools.thermia.modbus import read, read_exact
from tools.thermia.points import (FAST, MAPS, POINTS, VERSIONS, Point, alarm_inputs, inventory,
                                  recorded)
from tools.thermia.recorder import (BLOCKED, LOST, Reader, database, find_event, readings, record,
                                    report, save)
from tools.thermia.simulator import ALARM, Simulator
from tools.thermia.writer import SETTINGS, allowed, change, present, span

POINT = {p.name: p for p in POINTS}


class Pump(Simulator):
    """Remembers its requests, and can fail a change in three ways."""
    fault = None

    def reply(self, fc, address, count):
        self.requests.append((fc, address, count))
        if fc == 6 and self.fault == "refused":
            return bytes((fc | 128, 3))
        if fc == 6 and self.fault == "ignored":
            return struct.pack(">BHH", fc, address, count)
        answer = super().reply(fc, address, count)
        if fc == 6 and self.fault == "answer lost":
            raise ConnectionError("Closed on purpose")
        return answer

    def functions(self):
        return {fc for fc, _, _ in self.requests}

    def changes(self):
        return [request for request in self.requests if request[0] == 6]


@pytest.fixture
def pump(monkeypatch):
    monkeypatch.setattr(recorder, "GAP", 0)
    monkeypatch.setattr(writer.time, "sleep", lambda _: None)
    with Pump("12") as server:
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        server.reader = Reader(*server.server_address)
        server.address = ["127.0.0.1", "--port", str(server.server_address[1])]
        yield server
        server.reader.close()
        server.shutdown()
        thread.join()


# Reading

@pytest.mark.parametrize("fc", [0, 5, 6, 15, 16, 22, 23, 43])
def test_read_refuses_other_functions(fc):
    with pytest.raises(ValueError):
        read(None, 1, 1, fc, 0)


def test_values_are_decoded(pump):
    pump.set({(4, 13): -1234, (4, 39): 40000, (4, 48): 1, (4, 49): 2, (4, 83): 5, (4, 84): 1,
              (2, 66): 1})
    expected = {"outdoor_temperature": -12.34, "condenser_pump": 400, "compressor_hours": 65538,
                "meter_energy": 6554.1, "sum_alarm": 1}
    assert {name: pump.reader.sample(POINT[name])["value"] for name in expected} == expected


def test_missing_address_is_not_a_zero(pump):
    sample = pump.reader.sample(Point(4, 14, "not in the map"))
    assert (sample["value"], sample["raw"], sample["status"]) == (None, None, "exception 2")
    assert pump.reader.sample(POINT["compressor_rpm"])["value"] == 3600


@pytest.mark.parametrize("header, answer", [
    ((8, 0, 5, 1), b"\4\2\0\1"),  # Another transaction
    ((7, 1, 5, 1), b"\4\2\0\1"),  # Another protocol
    ((7, 0, 5, 2), b"\4\2\0\1"),  # Another unit
    ((7, 0, 5, 1), b"\3\2\0\1"),  # Another function
    ((7, 0, 5, 1), b"\4\4\0\1"),  # Wrong size
])
def test_wrong_answers_are_rejected(header, answer):
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.settimeout(2)
        theirs.sendall(struct.pack(">HHHB", *header) + answer)
        with pytest.raises(ConnectionError):
            read(ours, 1, 7, 4, 5)
        assert read_exact(theirs, 12) == struct.pack(">HHHBBHH", 7, 0, 6, 1, 4, 5, 1)


def test_closed_quiet_connection_is_opened_again(pump):
    assert pump.reader.sample(POINT["compressor_rpm"])["status"] == "ok"
    pump.reader.sock.shutdown(socket.SHUT_RDWR)
    assert pump.reader.sample(POINT["compressor_rpm"])["status"] == "ok"


# Register maps

def test_points_match_the_register_maps():
    assert len({p.name for p in POINTS}) == len({p[:2] for p in POINTS}) == len(POINTS)
    assert FAST <= set(POINT)
    for version in VERSIONS:
        rows = {(row["fc"], row["address"]): row for row in inventory(version)}
        assert len(rows) == {"10": 412, "12": 445, "14": 455, "17.1": 484}[version]
        assert version == "10" or all(p[:2] in rows for p in POINTS)
        for point in POINTS:
            row = rows.get(point[:2])
            if row is None:
                continue
            alarm = point.fc == 2 and "alarm" in row["name"].lower()
            assert point.divisor == row["divisor"], point
            assert (point.kind in ("bit", "alarm")) == (point.fc < 3), point
            assert (point.kind == "alarm") == alarm, point
            assert {"u32": "high", "u32le": "low"}.get(point.kind) == row["word"], point
            if row["unit"] not in (None, "on/off", "enum"):
                assert point.unit == row["unit"], point
        for setting in SETTINGS.values():
            assert rows[3, setting.address]["divisor"] == 100


@pytest.mark.parametrize("version", VERSIONS)
def test_every_alarm_input_is_recorded(version):
    inputs = alarm_inputs(version)
    assert len(inputs) == sum(row["fc"] == 2 and "alarm" in row["name"].lower()
                              for row in inventory(version)) >= 66
    points = recorded(version)
    assert set(inputs) <= set(points)
    assert len({p.name for p in points}) == len({p[:2] for p in points}) == len(points)
    assert [p.address for p in inputs if p.kind == "bit"] == [0, 1, 2, 3, 4]
    assert MAPS["sources"][version].startswith("https://")


def test_genesis_10_skips_points_that_it_does_not_have():
    names = {p.name for p in recorded("10")}
    assert "sum_alarm" in names and not names & {"inverter_temperature", "meter_energy"}


# Recording

def run(pump, folder, rounds, steps, log=None):
    """Record a number of rounds and call steps[n] before the n:th reading."""
    class Steps(Reader):
        count = 0

        def sample(self, point):
            self.count += 1
            steps.get(self.count, lambda reader: None)(self)
            return super().sample(point)

    db = database(folder / "pump.sqlite")
    reader = Steps(*pump.server_address)
    lines = [] if log is None else log
    try:
        assert record(reader, db, recorded("12"), folder / "reports", 0, rounds, log=lines.append)
    finally:
        reader.close()
    return db


def first_active(db, name):
    query = "SELECT MIN(rowid) FROM samples WHERE value=1 AND name=?"
    return db.execute(query, (name,)).fetchone()[0]


def test_the_cause_behind_the_sum_alarm_is_found(pump, tmp_path):
    hidden = {(2, 1): 1, (2, 66): 1, (2, 57): 1}  # Class B, the sum alarm and a cold brine
    db = run(pump, tmp_path, 14, {30: lambda _: pump.set(hidden)})
    cause = "brine_out_low_temperature_alarm"
    assert [event["name"] for event in db.execute("SELECT * FROM events")] == ["sum_alarm", cause]
    assert first_active(db, cause) - first_active(db, "sum_alarm") < 9 * (len(FAST) + 8)
    assert pump.functions() == {2, 4}


def test_every_point_gets_its_turn(pump, tmp_path):
    points = recorded("12")
    db = run(pump, tmp_path, (len(points) - len(FAST) + 1) // 2, {})
    names = db.execute("SELECT COUNT(DISTINCT name) FROM samples").fetchone()[0]
    assert names == len(points)
    assert pump.functions() == {1, 2, 3, 4}
    assert not db.execute("SELECT * FROM events").fetchall()


def test_lost_connection_is_one_event_and_recovers(pump, tmp_path):
    def cut(reader):
        reader.close()
        reader.target = "127.0.0.1", 1

    def mend(reader):
        reader.target = pump.server_address

    log = []
    db = run(pump, tmp_path, 8, {12: cut, 15: mend}, log)
    assert [event["name"] for event in db.execute("SELECT * FROM events")] == [LOST]
    assert log[0].startswith("Event 1: Connection lost (") and "refused" in log[0]
    assert log[1:] == ["Connected again"]
    statuses = [row["status"] for row in readings(db)]
    assert statuses.count(LOST) == 3 and statuses[-1] == "ok"


def test_blocked_connection_stops_with_advice(monkeypatch, tmp_path):
    def blocked(*_, **__):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(recorder.socket, "create_connection", blocked)
    log = []
    db = database(tmp_path / "pump.sqlite")
    assert not record(Reader("192.0.2.10"), db, recorded("12"), tmp_path, log=log.append)
    assert "Local Network" in log[0]
    assert [row["status"] for row in readings(db)] == [BLOCKED]


def test_report_is_saved_when_the_window_ends(pump, tmp_path, monkeypatch):
    clock, log = itertools.count(1_800_000_000), []
    monkeypatch.setattr(recorder.time, "time", lambda: next(clock))  # Each reading takes a second
    run(pump, tmp_path, 120, {20: lambda _: pump.set(ALARM)}, log)  # Just after the speed was read
    assert sorted(line.split(" saved")[0] for line in log[2:]) == [
        "Event 1: report", "Event 2: report"]
    page = (tmp_path / "reports" / "event-2.html").read_text(encoding="utf-8")
    speed = next(line for line in page.splitlines() if line.startswith("<tr><td>Compressor speed"))
    assert speed.index("<td>3600 ") < speed.index("<td>0 ")  # Before and after the alarm
    assert "<h1>Inverter communication alarm</h1>" in page and "<li>Alarm class A " in page
    assert "before that time had passed" not in page


def sample(name, value, stamp):
    point = POINT[name]
    row = stamp, point.fc, point.address, name, None, value, point.unit, "ok", 1
    return point, dict(zip(recorder.COLUMNS, row))


def test_reading_the_file_does_not_stop_the_recording(tmp_path):
    db, other = database(tmp_path / "pump.sqlite"), database(tmp_path / "pump.sqlite")
    db.execute("PRAGMA busy_timeout=0")
    save(db, [sample("compressor_rpm", 1800, stamp) for stamp in range(2000)], set())
    rows = readings(other)
    assert next(rows)["time"] == 0  # This read is still open while the recorder saves
    save(db, [sample("compressor_rpm", 1800, 2000)], set())
    assert len(list(rows)) == 1999


def test_alarm_that_comes_and_goes_makes_one_event_per_window(tmp_path):
    db, active, found = database(tmp_path / "pump.sqlite"), set(), []
    for stamp in range(0, 2000, 5):  # On for 5 s, off for 5 s
        found += save(db, [sample("phase_alarm", stamp // 5 % 2, stamp)], active)
    assert found == [(1, "phase_alarm"), (2, "phase_alarm"), (3, "phase_alarm")]
    assert [row["time"] for row in db.execute("SELECT time FROM events")] == [5, 905, 1805]


def test_event_window_and_values_around_the_alarm(tmp_path):
    db = database(tmp_path / "pump.sqlite")
    now = time.time() - 5000
    for offset, rpm in (-1801, 1111), (-1800, 2222), (-5, 3333):
        save(db, [sample("compressor_rpm", rpm, now + offset)], set())
    save(db, [sample("demand", 3, now - 5)], set())
    save(db, [sample("compressor_rpm", 4444, now - 1), sample("inverter_alarm", 1, now),
              sample("demand", 77, now + 1)], set())  # The round that sees the alarm
    for offset, rpm in (5, 5555), (900, 6666), (901, 7777):
        save(db, [sample("compressor_rpm", rpm, now + offset)], set())
    values = [row["value"] for row in readings(db, find_event(db, 1))]
    assert values == [2222, 3333, 3, 4444, 1, 77, 5555, 6666]
    report(db, tmp_path / "event.html", 1)
    page = (tmp_path / "event.html").read_text(encoding="utf-8")
    demand, speed = [line for line in page.splitlines()
                     if line.startswith(("<tr><td>Demand", "<tr><td>Compressor speed"))]
    assert "<td>hot water " in demand and "<td>77 " in demand  # An unknown code stays a number
    # 4444 was read just before the alarm in the same round, so it is neither before nor after
    assert "<td>3333 " in speed and "<td>5555 " in speed and "4444" not in speed
    assert "1111" not in page and "7777" not in page
    with pytest.raises(ValueError):
        report(db, tmp_path / "event.html", 2)


def test_long_recording_makes_a_small_page(tmp_path):
    db = database(tmp_path / "pump.sqlite")
    save(db, [sample("compressor_rpm", 9000 if n == 30000 else 1000 + n % 7, n * 5)
              for n in range(60000)], set())
    report(db, tmp_path / "all.html")
    page = (tmp_path / "all.html").read_text(encoding="utf-8")
    assert len(page) < 30000 and "1000–9000 rpm" in page  # The single peak is still there


# Changing settings

def journal_rows(journal):
    return [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]


def test_change_is_sent_once_and_read_back(pump, tmp_path):
    journal, log = tmp_path / "writes.jsonl", []
    assert change(pump.reader, "comfort_wheel", "21,5", "20", journal, log.append) is True
    assert pump.changes() == [(6, 5, 2150)] and pump.registers[3, 5] == 2150
    assert "is now 21.5 °C (was 20 °C)" in log[0]
    assert [(row["result"], row["before"], row["value"]) for row in journal_rows(journal)] == [
        ("sending", 20, 21.5), ("confirmed", 20, 21.5)]
    assert change(pump.reader, "comfort_wheel", "21.5", "21.5", journal, log.append) is True
    assert "already 21.5 °C. Nothing was written" in log[1] and len(pump.changes()) == 1


def test_range_follows_the_other_settings():
    now = {3: 5000, 4: 2000, 5: 2000, 16: 1700, 22: 4500, 23: 5300,
           **{6 + i: 2200 + 400 * i for i in range(7)}}
    assert {name: allowed(name, now) for name in SETTINGS} == {
        "comfort_wheel": (1500, 2500),
        "curve_1": (2000, 2600),  # The pump's lower limit, and the next point
        "curve_2": (2200, 3000), "curve_3": (2600, 3400), "curve_4": (3000, 3800),
        "curve_5": (3400, 4200), "curve_6": (3800, 4600),
        "curve_7": (4200, 5000),  # The previous point, and the pump's upper limit
        "heating_stop": (1200, 2200),  # 5 °C at a time
        "hot_water_start": (4000, 4800),  # 5 °C below the stop
        "hot_water_stop": (5000, 5800),  # 5 °C above the start
    }
    extreme = {**now, 3: 9000, 4: 0, **{6 + i: 900 + 1000 * i for i in range(7)}}
    assert allowed("curve_1", extreme)[0] == 1000 and allowed("curve_7", extreme)[1] == 6500
    assert span(*allowed("curve_1", now)) == "20 °C – 26 °C"
    assert span(*allowed("curve_1", {**now, 6: 900, 7: 800})) == "nothing"


def test_every_setting_accepts_its_range_and_nothing_beyond(pump, tmp_path):
    start, now = dict(pump.registers), present(pump.reader)
    for name, setting in SETTINGS.items():
        before = now[setting.address] / 100
        for limit, beyond in zip(allowed(name, now), (-1, 1)):
            with pytest.raises(ValueError, match="at the moment. Nothing was written"):
                change(pump.reader, name, (limit + beyond) / 100, before, tmp_path / "journal")
            assert pump.registers == start
            assert change(pump.reader, name, limit / 100, before, tmp_path / "journal")
            assert pump.registers == {**start, (3, setting.address): limit}
            pump.registers.update(start)


@pytest.mark.parametrize("value, expected, reason", [
    ("21", "19", "The pump has 20 °C, not 19 °C"), ("21", "", "not a number"),
    ("warm", "20", "not a number"), ("nan", "20", "not a number"), ("inf", "20", "not a number"),
    ("20.001", "20", "more than two decimals"), ("2100", "20", "15 °C – 25 °C")])
def test_nothing_is_sent_when_a_check_fails(pump, tmp_path, value, expected, reason):
    with pytest.raises(ValueError, match=f"{reason}.*Nothing was written"):
        change(pump.reader, "comfort_wheel", value, expected, tmp_path / "journal")
    assert not pump.changes() and not (tmp_path / "journal").exists()


@pytest.mark.parametrize("major", [9, 10, 13, 14, 17])
def test_other_versions_are_not_changed(pump, tmp_path, major):
    pump.set({(4, 57): major})
    with pytest.raises(ValueError, match="only on Genesis 12"):
        change(pump.reader, "comfort_wheel", "21", "20", tmp_path / "journal")
    with pytest.raises(SystemExit):  # The version cannot be chosen by hand
        main(["set", *pump.address, "comfort_wheel", "21", "--expect", "20", "--map", "12"])
    assert not pump.changes()


@pytest.mark.parametrize("fault, result, answer", [
    ("answer lost", "confirmed", "no answer"), ("ignored", "not confirmed", "accepted"),
    ("refused", "not confirmed", "refused, exception 3")])
def test_failed_change_is_never_repeated(pump, tmp_path, fault, result, answer):
    pump.fault = fault
    journal, log = tmp_path / "writes.jsonl", []
    done = change(pump.reader, "curve_4", "35", "34", journal, log.append)
    assert done is (result == "confirmed") and pump.changes() == [(6, 9, 3500)]
    last = journal_rows(journal)[-1]
    assert last["result"] == result and last["answer"].startswith(answer)
    assert last["after"] == (35 if done else 34)


def test_unknown_result_is_reported(pump, tmp_path, monkeypatch):
    def gone(*_, **__):
        raise ConnectionRefusedError("Connection refused")

    pump.fault = "answer lost"
    pump.reader.sample(POINT["compressor_rpm"])  # Connected before the network goes down
    monkeypatch.setattr(recorder.socket, "create_connection", gone)
    journal, log = tmp_path / "writes.jsonl", []
    assert change(pump.reader, "comfort_wheel", "21", "20", journal, log.append) is False
    assert "its result is not known" in log[0] and len(pump.changes()) == 1
    assert journal_rows(journal)[-1]["result"] == "unknown"


def test_interrupted_change_is_in_the_journal(pump, tmp_path, monkeypatch):
    def interrupted(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(writer, "exchange", interrupted)
    journal = tmp_path / "writes.jsonl"
    assert change(pump.reader, "comfort_wheel", "21", "20", journal, [].append) is False
    last = journal_rows(journal)[-1]
    assert (last["result"], last["answer"], last["after"]) == ("unknown", "interrupted", None)


def test_no_journal_no_change(pump, tmp_path):
    with pytest.raises(OSError):
        change(pump.reader, "comfort_wheel", "21", "20", tmp_path / "missing" / "journal")
    assert not pump.changes()


# Command line

def test_commands(pump, tmp_path, monkeypatch, capsys):
    def output(*args):
        assert not main([str(arg) for arg in args])  # Exit code 0
        return capsys.readouterr().out

    monkeypatch.chdir(tmp_path)
    output("scan", *pump.address, "old.json", "--settings")
    assert "curve_7              46 °C   42 °C – 51 °C (-40 °C outdoors)\n" in output(
        "settings", *pump.address)
    output("set", *pump.address, "comfort_wheel", 21, "--expect", 20)
    assert (tmp_path / "thermia-writes.jsonl").exists()
    output("scan", *pump.address, "new.json", "--settings")
    assert output("compare", "old.json", "new.json") == (
        "FC03/5    Comfort wheel setting: 20 -> 21\n1 of 196 addresses differ\n")
    with pytest.raises(ValueError, match="exists already"):
        main(["scan", *pump.address, "old.json"])
    pump.set({(2, 0): 1, (2, 85): 1})
    assert output("alarms", *pump.address).endswith(
        "67 of 67 alarm inputs read, 2 active\n  Alarm class A\n  Missing secondary unit alarm\n")
    snapshot = output("snapshot", *pump.address)
    assert "Outdoor temperature               -12 °C\n" in snapshot
    assert "Demand                            heating\n" in snapshot
    assert output("catalog", "12", "comfort wheel") == (
        "FC03/5    Comfort wheel setting  /100  (page 16)\n")

    run(pump, tmp_path, 3, {5: lambda _: pump.set(ALARM)}).close()
    assert "Inverter communication alarm" in output("events", "pump.sqlite")
    output("export", "pump.sqlite", "data.csv", "--event", 1)
    with open("data.csv", encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    assert (row["name"], row["value"], row["time"][10]) == ("compressor_rpm", "3600.0", "T")
    output("report", "pump.sqlite", "page.html")
    assert "2 events" in (tmp_path / "page.html").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):  # Not over the recording
        main(["report", "pump.sqlite", "pump.sqlite"])


@pytest.mark.parametrize("version, expected", [
    ((10, 0), "10"), ((12, 1), "12"), ((14, 3), "14"), ((17, 1), "17.1"), ((17, 4), "17.1"),
    ((9, 1), None), ((13, 0), None), ((15, 0), None), ((17, 0), None)])
def test_register_map_follows_the_software_version(pump, version, expected, capsys):
    pump.set({(4, 57): version[0], (4, 58): version[1]})
    if expected:
        main(["alarms", *pump.address])
        assert f"register map {expected}\n" in capsys.readouterr().out
    else:
        with pytest.raises(ValueError, match="no register map"):
            main(["alarms", *pump.address])


@pytest.mark.parametrize("command", [
    ["alarms"], ["settings"], ["set", "comfort_wheel", "21", "--expect", "20"]])
def test_unreachable_pump_gives_advice(monkeypatch, command):
    monkeypatch.setattr(recorder, "GAP", 0)
    with pytest.raises((ConnectionError, ValueError), match="BMS menu"):
        main([command[0], "127.0.0.1", *command[1:], "--port", "1"])
