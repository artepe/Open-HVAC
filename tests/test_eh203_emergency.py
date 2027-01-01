"""Offline acceptance checks for the emergency panel. Never open a serial port."""
from unittest.mock import patch

import pytest

from tools.eh203_panel.__main__ import Monitor
from tools.eh203_panel.display import checked, demo_blocks
from tools.eh203_panel.writer import FIELDS, OPTIONS, Simulated, WriteRefused, write_field


def demo_monitor():
    preview, blocks, stamp = demo_blocks()
    return Monitor(None, preview, True, writes=True, sim=(Simulated(blocks), stamp))


def current(monitor, key):
    view = monitor.archive["view"]
    return next(f for f in view["fields"] + view["controls"] if f["key"] == key)


@pytest.mark.parametrize("key", sorted(FIELDS))
def test_round_trip_every_edit(key):
    monitor = demo_monitor()
    sim = monitor.sim[0]
    initial = dict(sim.blocks)
    before = current(monitor, key)
    f = FIELDS[key]
    number = f.decode(bytes.fromhex(before["raw"]))
    if key in OPTIONS:
        value = next(i for i in OPTIONS[key] if i != number)
    else:
        value = number + f.step if number < f.high else number - f.step
    with patch.object(sim, "respond", wraps=sim.respond) as spy:
        entry = monitor.write(key, str(value), before["raw"])
        assert entry["result"] == "verified"
        assert float(current(monitor, key)["value"]) == float(value)
        assert monitor.undo(entry["n"])["result"] == "verified"
        sent = [call.args[0][4] for call in spy.call_args_list if call.args[0][1] == 0x82]
        assert sent == [f.id, f.id]
    assert initial == sim.blocks


def test_packed_mode_isolation_and_undo_after_adjacent_change():
    mon = demo_monitor()
    entry = mon.write("l2_mode", 2, "00")
    mon.write("l1_mode", 1, "20")
    mon.write("dhw_mode", 6, "00")
    assert mon.sim[0].blocks[42] == bytes([6, 33])
    with pytest.raises(WriteRefused, match="changed"):
        mon.undo(entry["n"])


def test_controlled_profile_only():
    mon = demo_monitor()
    sim = mon.sim[0]
    sim.blocks[1] = sim.blocks[1][:8] + bytes([218]) + sim.blocks[1][9:]
    with pytest.raises(WriteRefused, match="not writable"):
        mon.write("l1_motor_type", 1, "01")
    assert mon.write("l1_room_setpoint", 22, "00 d7")["result"] == "verified"
    with pytest.raises(WriteRefused, match="different controller"):
        mon.write("l1_room_setpoint", 23, "00 dc", generation=3)


@pytest.mark.parametrize("key,value", [
    ("l2_curve_x3", 15), ("pressure_filling_alarm", 3), ("signal_max", 0), ("dhw_mode", 1),
    ("r1_override", 24), ("r2_config", 2), ("l1_motor_type", 4), ("dhw_alarm_delay", 635),
    ("l1_curve_x2", -20), ("l1_mode", -1), ("r1_config", 2), ("l1_room_gain", 8),
])
def test_bad_entry_no_writes(key, value):
    mon = demo_monitor()
    sim = mon.sim[0]
    with patch.object(sim, "respond", wraps=sim.respond) as spy:
        with pytest.raises(WriteRefused):
            mon.write(key, value, current(mon, key)["raw"])
        assert all(call.args[0][1] == 0x81 for call in spy.call_args_list)


def test_do_not_overwrite_relay_timer():
    mon = demo_monitor()
    sim = mon.sim[0]
    sim.blocks[59] = bytes.fromhex("00 00 30 02")
    with pytest.raises(WriteRefused, match="timer"):
        write_field(sim.client(checked), sim.blocks[1], "r2_override", 0, "30")


def test_demo_curve_mode_and_room_delay_mirrors():
    mon = demo_monitor()
    mon.write("l2_curve_type", 1, "00")
    assert current(mon, "l1_curve_type")["value"] == "1"
    mon.write("room_delay", 1, "05")
    assert mon.sim[0].blocks[14][16] == 10
    assert len(mon.archive["view"]["fields"]) == 88
    assert len(mon.archive["view"]["controls"]) == 5


def schedule_write(m, key, **params):
    expected = b"".join(m.sim[0].blocks[k] for k in range(4, 8)).hex()
    return m.write(key, params, expected, generation=m.generation)


def test_pair_create_move_and_remove():
    m = demo_monitor()
    entry = schedule_write(m, "l2_week", start=1320, stop=360, days=65)
    assert entry["result"] == "verified"
    assert [s["id"] for s in entry["steps"]] == [4, 5]
    events = [e for e in m.archive["view"]["programs"] if e["name"].startswith("L2")]
    assert [(e["time"], e["weekday_mask"]) for e in events] == [("22:00", 65), ("06:00", 3)]
    with pytest.raises(WriteRefused, match="separately"):
        schedule_write(m, "l2_week", start=1210, stop=330, days=8)
    moved = schedule_write(m, "l2_week", start=1210, stop=330, days=65)
    assert [s["id"] for s in moved["steps"]] == [4]
    cleared = schedule_write(m, "l2_week", remove=True)
    assert [s["id"] for s in cleared["steps"]] == [5]
    assert [e["name"] for e in m.archive["view"]["programs"]] == ["L1 reduction"] * 2
    with pytest.raises(WriteRefused):
        m.undo(entry["n"])


def test_no_activation_after_failed_staging():
    m = demo_monitor()
    sim = m.sim[0]
    real = sim.respond
    sent = []

    def lost(request):
        if request[1] == 0x82:
            sent.append(request[4])
            raise TimeoutError
        return real(request)

    with patch.object(sim, "respond", side_effect=lost):
        result = schedule_write(m, "l2_week", start=1260, stop=360, days=31)
    assert result["result"] == "mismatch" and sent == [4]


def test_clock_sets_weekday_first_and_reports_pending():
    from datetime import datetime

    from tools.eh203_panel.programs import write_action

    sim = demo_monitor().sim[0]
    expected = (sim.blocks[40]+sim.blocks[2][:-1]).hex()
    now = datetime(2026, 12, 30, 21, 17, 25)
    result = write_action(sim.client(checked), sim.blocks[1], "sync_clock", {}, expected, now=lambda: now)
    assert [s["id"] for s in result["steps"]] == [40, 2]
    assert result["result"] == "pending" and sim.blocks[40] == bytes([3])
    assert sim.blocks[2] == bytes.fromhex("07 ea 0c 1e 15 11 19")
    with pytest.raises(WriteRefused, match="changed"):
        write_action(sim.client(checked), sim.blocks[1], "sync_clock", {}, expected)


def test_complex_stale_and_out_of_scope_schedules_blocked():
    m = demo_monitor()
    with pytest.raises(WriteRefused, match="changed"):
        m.write("l2_week", {}, "00", generation=0)
    with pytest.raises(WriteRefused):
        schedule_write(m, "dhw_week", start=700, stop=900, days=127)
    with pytest.raises(WriteRefused, match="Invalid schedule"):
        schedule_write(m, "l2_week", start=1440, stop=500, days=128)
    m.sim[0].blocks[5] = bytes([1, 1, 1])+bytes(11)+bytes([16, 32, 16])+bytes(14)
    with pytest.raises(WriteRefused, match="Complex"):
        schedule_write(m, "l1_week", remove=True)


def test_three_point_flat_curve_can_fix_each_unused_point_independently():
    mon = demo_monitor()
    sim = mon.sim[0]
    sim.blocks[65] = bytes([1, 65, 50, 65, 28, 65]) + sim.blocks[65][6:]
    sim.blocks[66] = bytes([1]) + sim.blocks[66][1:]
    mon.write("l1_curve_y2", 65, "32")
    mon.write("l1_curve_y4", 65, "1c")
    with pytest.raises(WriteRefused, match="rise"):
        mon.write("l1_curve_y3", 64, "41")
    mon.write("l1_curve_y5", 64, "41")
    mon.write("l1_curve_y3", 64, "41")
    assert sim.blocks[65][1:6] == bytes([65, 65, 64, 65, 64])


@pytest.mark.parametrize("poll_time", [42.0, 12345.0], ids=["fresh-boot", "long-uptime"])
def test_live_path_locks_linked_settings_until_full_poll(tmp_path, poll_time):
    import time

    from tools.eh203_panel import display

    preview, blocks, stamp = demo_blocks()
    mon = Monitor(str(tmp_path), writes=True)
    mon.cache = dict(blocks)
    mon.state["view"] = preview["view"]
    mon.at_clock = stamp
    mon.last_sample = time.monotonic()
    sim = Simulated(blocks)
    with patch("tools.eh203_panel.__main__.Client") as mocked:
        mocked.return_value.__enter__.return_value = sim.client(checked)
        mon.write("l1_curve_y1", 56, "37")
        assert mon.needs_poll
        with pytest.raises(WriteRefused, match="Read the controller"):
            mon.write("l1_curve_y1", 55, "38")
    assert mon.snapshot()["view"]["time"] == preview["view"]["time"]
    with (
        patch("tools.eh203_panel.__main__.time.monotonic", return_value=poll_time),
        patch("tools.eh203_panel.__main__.sample", return_value=(sim.blocks, stamp, {})) as sample,
    ):
        mon.poll()
        assert sample.call_args.args[1] is None
    assert not mon.needs_poll and mon.cache[12][0] == 56
    assert mon.snapshot()["view"]["raw"][12] == display.describe(sim.blocks, stamp)["raw"][12]
