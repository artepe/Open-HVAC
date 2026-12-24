"""CTC readings and settings against a simulated pump. No hardware needed."""
import json
import struct
import threading

import pytest

from tools.ctc import ctc_bms, simulator
from tools.ctc.__main__ import main
from tools.ctc.ctc_bms import (LIMITS, STATES, Refused, alarms, blocks, change, decode, documented,
                               in_use, read, registers, span)
from tools.ctc.modbus import Client, ModbusError
from tools.ctc.simulator import ALARM, Simulator

REGISTERS = registers()


class Pump(Simulator):
    """Remembers its requests, and can fail a change in three ways."""
    fault = None

    def reply(self, function, body):
        self.requests.append((function, *struct.unpack(">HH", body[:4]), body[5:]))
        if function == 16 and self.fault == "refused":
            return bytes((function | 128, 3))
        if function == 16 and self.fault == "ignored":
            return bytes([function]) + body[:4]
        answer = super().reply(function, body)
        if function == 16 and self.fault == "answer lost":
            raise ConnectionError("Closed on purpose")
        return answer

    def changes(self):
        return [request for request in self.requests if request[0] != 3]


@pytest.fixture
def pump(monkeypatch):
    monkeypatch.setattr(ctc_bms.time, "sleep", lambda _: None)
    with Pump() as server:
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        server.client = Client(*server.server_address)
        server.address = ["127.0.0.1", "--port", str(server.server_address[1])]
        yield server
        server.shutdown()
        thread.join()


def values(pump, *keys):
    words = read(pump.client, {address for key in keys for address in REGISTERS[key].addresses})
    return [REGISTERS[key].value(decode(REGISTERS[key], words)) for key in keys]


def raw(key, value):
    return round(value * REGISTERS[key].divisor) & 0xFFFF


# Register list

def test_list_follows_the_document():
    numbers = [register.number for register in REGISTERS.values()]
    assert len(REGISTERS) == 555 and numbers == sorted(set(numbers))
    assert len({register.name for register in REGISTERS.values()}) == 553
    assert all(register.products for register in REGISTERS.values())
    assert {register.divisor for register in REGISTERS.values()} == {1, 2, 10}
    assert {register.states for register in REGISTERS.values()} == {"", *STATES}
    # Examples in CTC's text: the limits of the outlet temperature, and bit 7 for the pool
    assert REGISTERS["hot_water_outlet"].limits == (60006, 60007, 60008)
    assert REGISTERS["pool_min_speed"].use == (62500, 7)
    # From the first, last and an odd row of the table
    assert REGISTERS["outdoor"].use == (62531, 4) and not REGISTERS["outdoor"].limits
    assert REGISTERS["hs4_heating_on_time"].limits == (60684, 60685, 60686)
    assert REGISTERS["periodic_hot_water"].use == (62554, 1)
    assert REGISTERS["heater_energy"].addresses == (62191, 62329)
    assert set(LIMITS) == set(simulator.OWN) <= set(REGISTERS)


def test_requests_stay_within_the_list():
    for wanted in (documented(), {61500, 61591, 61602, 62000, 62099, 62100}, {62187, 62191}):
        asked = [range(first, first + count) for first, count in blocks(wanted)]
        assert all(len(block) <= 100 and documented().issuperset(block) for block in asked)
        assert wanted <= {address for block in asked for address in block}
    assert list(blocks({62000, 62099, 62100})) == [(62000, 100), (62100, 1)]
    assert list(blocks({62187, 62191})) == [(62187, 1), (62191, 1)]
    assert not list(blocks(()))


# Reading

def test_values_are_decoded(pump):
    pump.set({"outdoor": -12.3, "heater_energy": 3 * 65536 + 5, "hp1_energy": 65536 + 7,
              "extra_hot_water": 1.5, "hp1_status": 12, "hot_water": 600, "return": -61})
    keys = ("outdoor", "heater_energy", "hp1_energy", "extra_hot_water", "status", "hp1_status",
            "hot_water", "return")
    assert values(pump, *keys) == [-12.3, 196613, 65543, 1.5, "Heating", "Unknown (12)", None, None]
    pump.words[62214] = 65535  # Only this row is signed in the document, the counter is not
    assert values(pump, "hp1_running_time") == [65535]


def test_only_registers_in_use(pump):
    found = {register.key for register in in_use(pump.client)}
    assert {"outdoor", "hs1_flow", "hs2_flow", "hp1_status", "hot_water_mode"} <= found
    assert not found & {"hs3_flow", "hp2_status", "pool", "solar_out", "wood_boiler"}
    pump.words[62531] &= ~(1 << 4)
    assert "outdoor" not in {register.key for register in in_use(pump.client)}
    assert pump.requests == [(3, 62500, 15, b""), (3, 62531, 24, b"")] * 2


def test_older_display_without_the_last_registers(pump):
    pump.words = {address: word for address, word in pump.words.items()
                  if address < 62285 or 62500 <= address < 62550}
    found = {register.key: register for register in in_use(pump.client)}
    assert "outdoor" in found and max(found.values()).number < 62300
    keys = "outdoor", "hot_water_capacity", "hp1_energy", "heater_energy"
    assert values(pump, *keys) == [-8.3, 87.0, None, None]  # Half of the last one is missing
    assert alarms(pump.client) is None


def test_other_errors_are_not_hidden():
    class Busy:
        def read(self, address, count):
            raise ModbusError("Modbus exception 6", 6)

    with pytest.raises(ModbusError):
        read(Busy(), {62000})


def test_alarms_like_in_the_document(pump):
    assert alarms(pump.client) == [[], []]
    assert pump.requests == [(3, 65133, 1, b"")]
    pump.alarms, pump.infos = ALARM
    assert alarms(pump.client) == [["E155 SmartControl", "E158 Ventilation filter"],
                                   ["I002 Heating system 1 off", "I003 Cooling active"]]
    assert pump.requests[1:] == [(3, 65133, 1, b""), (3, 65010, 4, b""), (3, 65060, 4, b"")]
    pump.alarms, pump.infos = [(1, 35), (0, 999)], []
    assert alarms(pump.client) == [["E035 High pressure switch (heat pump)", "E999"], []]
    pump.alarms = [(1, 40)] * 200  # More than the list has room for
    assert len(alarms(pump.client)[0]) == 25


# Changes

def sent(log):
    return lambda register, before, target: log.append((register.key, before, target))


@pytest.mark.parametrize("key", LIMITS)
def test_limits_of_every_setting(pump, key):
    register = REGISTERS[key]
    pump.words[register.use[0]] |= 1 << register.use[1]
    now, *_ = values(pump, key)
    allowed = span(register, read(pump.client, register.limits))
    for limit, beyond in ((allowed.minimum, -allowed.step), (allowed.maximum, allowed.step)):
        start = dict(pump.words)
        if not register.states:
            with pytest.raises(Refused, match="can be set to: .* Nothing was written"):
                change(pump.client, key, (limit + beyond) / register.divisor, now, [].append)
        assert pump.words == start
        done = change(pump.client, key, register.value(limit), now, sent([]))
        assert done.after == done.sent == limit
        assert pump.words == {**start, register.number: limit & 0xFFFF}
        pump.words.update(start)
    assert {(function, address, count) for function, address, count, _ in pump.changes()} == (
        {(16, register.number, 1)})


@pytest.mark.parametrize("key, value, expected, reason", [
    ("hs1_inclination", 46, 44, "The pump has 45.0 °C, not 44.0 °C"),
    ("hs1_inclination", "", 45, "not a number"), ("hs1_inclination", "nan", 45, "not a number"),
    ("hs1_inclination", "inf", 45, "not a number"), ("hs1_inclination", 46, "", "not a number"),
    ("hs1_inclination", "46.05", 45, "too many decimals"),
    ("hs1_inclination", "46.5", 45, "in steps of 1.0"), ("hs1_inclination", 460, 45, "25.0 – 85.0 °C"),
    ("hs1_night_room", -11, -2, "-10.0 – 0.0 °C"),  # The pump would allow -40
    ("hot_water_mode", "Custom", "Normal", "Economy, Normal, Comfort"),
    ("hot_water_mode", "warm", "Normal", "cannot be warm"), ("hot_water_mode", 2, 1, "cannot be 2"),
    ("hs3_inclination", 46, 0, "not in use"), ("hs1_max_flow", 50, 55, "cannot be changed"),
    ("outdoor", 5, -8.3, "cannot be changed")])
def test_nothing_is_sent_when_a_check_fails(pump, key, value, expected, reason):
    log = []
    with pytest.raises(Refused, match=f"{reason}.* Nothing was written"):
        change(pump.client, key, value, expected, sent(log))
    assert not pump.changes() and not log


def test_limits_of_the_pump_come_first(pump):
    maximum, minimum, step = REGISTERS["hs1_inclination"].limits
    pump.words.update({maximum: 700, minimum: 330, step: 20})
    with pytest.raises(Refused, match="33.0 – 69.0 °C in steps of 2.0"):
        change(pump.client, "hs1_inclination", 46, 45, sent([]))
    assert change(pump.client, "hs1_inclination", 47, 45, sent([])).after == 470
    pump.words.update({maximum: 900, minimum: 200})  # Wider than ours, which are 25 and 85
    with pytest.raises(Refused, match="26.0 – 84.0 °C in steps of 2.0"):
        change(pump.client, "hs1_inclination", 25, 47, sent([]))
    pump.words.update({maximum: 0, minimum: 0, step: 0})
    with pytest.raises(Refused, match="no usable limits"):
        change(pump.client, "hs1_inclination", 46, 47, sent([]))
    del pump.words[maximum]
    with pytest.raises(Refused, match="no usable limits"):
        change(pump.client, "hs1_inclination", 46, 47, sent([]))
    assert len(pump.changes()) == 1


def test_same_value_is_not_sent(pump):
    done = change(pump.client, "hot_water_mode", "NORMAL", "normal", sent([]))
    assert done.answer == "nothing to change" and not pump.changes()


@pytest.mark.parametrize("fault, after, answer", [
    ("answer lost", 460, "no answer"), ("ignored", 450, "accepted"),
    ("refused", 450, "refused, exception 3")])
def test_failed_change_is_never_repeated(pump, fault, after, answer):
    pump.fault, log = fault, []
    done = change(pump.client, "hs1_inclination", "46", "45", sent(log))
    assert (done.before, done.sent, done.after) == (450, 460, after)
    assert done.answer.startswith(answer) and log == [("hs1_inclination", 450, 460)]
    assert pump.changes() == [(16, 61513, 1, struct.pack(">H", 460))]


def test_stopped_just_before_sending(pump):
    def stop(*_):
        raise OSError("The disk is full")

    with pytest.raises(OSError, match="disk"):
        change(pump.client, "hs1_inclination", 46, 45, stop)
    assert not pump.changes()


def test_unknown_result(pump, monkeypatch):
    write = pump.client.write

    def cut(*args):
        try:
            write(*args)
        finally:
            pump.client.port = 1

    monkeypatch.setattr(pump.client, "write", cut)
    done = change(pump.client, "hs1_adjustment", -1, 0, sent([]))
    assert done.after is None and done.sent == -10 and len(pump.changes()) == 1
    with pytest.raises(Refused, match="could not be read.*Nothing was written"):
        change(pump.client, "hs1_adjustment", 0, -1, sent([]))


# Command line

def journal(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_commands(pump, tmp_path, monkeypatch, capsys):
    def output(*args, code=0):
        assert int(main([str(arg) for arg in args]) or 0) == code
        return capsys.readouterr().out

    monkeypatch.chdir(tmp_path)
    pump.alarms, pump.infos = ALARM
    assert "Active alarms: 2\n  E155 SmartControl\n" in output("alarms", *pump.address)
    snapshot = output("snapshot", *pump.address)
    assert "Outdoor temperature                                       -8.3 °C\n" in snapshot
    assert "Heat pump 1 status                                        Heating\n" in snapshot
    assert "Pool" not in snapshot
    settings = output("settings", *pump.address)
    assert "hs1_inclination             45.0 °C     25.0 – 85.0 °C in steps of 1.0\n" in settings
    assert "hot_water_mode              Normal      Economy, Normal, Comfort\n" in settings
    assert settings.index("does not change") < settings.index("hs1_max_flow")

    assert output("set", *pump.address, "hs1_inclination", 46, "--expect", 45) == (
        "hs1_inclination is now 46.0 °C (was 45.0 °C). Check it on the pump's display.\n")
    assert "already 46.0 °C. Nothing" in output(
        "set", *pump.address, "hs1_inclination", 46, "--expect", 46)
    rows = journal(tmp_path / "ctc-writes.jsonl")
    assert [row["result"] for row in rows] == ["sending", "confirmed"]
    assert (rows[1]["setting"], rows[1]["register"]) == ("hs1_inclination", 61513)
    assert (rows[1]["before"], rows[1]["value"], rows[1]["after"]) == (45, 46, 46)
    pump.fault = "refused"
    assert "not confirmed (refused, exception 3). The pump has Normal" in output(
        "set", *pump.address, "hot_water_mode", "comfort", "--expect", "normal", code=1)
    assert journal(tmp_path / "ctc-writes.jsonl")[-1]["result"] == "not confirmed"
    with pytest.raises(OSError):  # No journal, no change
        main(["set", *pump.address, "hs1_inclination", "47", "--expect", "46",
              "--journal", str(tmp_path / "missing" / "journal")])
    assert len(pump.changes()) == 2

    assert "1328 of 1328 addresses answered" in output("scan", *pump.address, "scan.json")
    words = json.loads((tmp_path / "scan.json").read_text(encoding="utf-8"))["words"]
    assert words["61513"] == 460 and words["65011"] == 155
    with pytest.raises(ValueError, match="exists already"):
        main(["scan", *pump.address, "scan.json"])
    assert output("catalog", "curve inclination").count("\n") == 4
    assert "62000  outdoor " in output("catalog", "OUTDOOR")


def test_interrupted_change_is_in_the_journal(pump, tmp_path, monkeypatch):
    def interrupted(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(Client, "write", interrupted)
    path = tmp_path / "writes.jsonl"
    with pytest.raises(KeyboardInterrupt):
        main(["set", *pump.address, "hs1_inclination", "46", "--expect", "45", "--journal", str(path)])
    assert [row["result"] for row in journal(path)] == ["sending", "unknown"]


@pytest.mark.parametrize("command", [
    ["alarms"], ["snapshot"], ["settings"], ["scan", "scan.json"]])
def test_unreachable_pump_gives_advice(command, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConnectionError, match="Installer / Define / Remote Control"):
        main([command[0], "127.0.0.1", *command[1:], "--port", "1"])
    assert not list(tmp_path.iterdir())


def test_display_without_the_list(pump):
    pump.words = dict.fromkeys(pump.words, 0)
    with pytest.raises(ValueError, match="which registers are in use"):
        main(["snapshot", *pump.address])
