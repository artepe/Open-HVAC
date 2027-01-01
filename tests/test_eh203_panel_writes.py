"""Guarded EH-203 setting writes against the simulator and a fake serial port. No device."""
from unittest.mock import patch

import pytest

from ouman_native.protocol import ProtocolError, checksum, write_ack, write_request
from ouman_native.serial_client import Client
from tools.eh203_panel import display
from tools.eh203_panel.__main__ import Monitor
from tools.eh203_panel.writer import FIELDS, Journal, Simulated, WriteRefused, write_field
from test_ouman_native import Port


def setup():
    preview, blocks, stamp = display.demo_blocks()
    sim = Simulated(blocks)
    return sim, sim.client(display.checked), blocks


def raw(blocks, key):
    f = FIELDS[key]
    return blocks[f.id][f.offset:f.offset + f.width].hex(" ")


def test_frame_matches_bench_trial():
    block = bytes(31)
    frame = write_request(13, block)
    assert frame[:5] == bytes.fromhex("02 82 21 00 0D") and len(frame) == 37
    assert frame[-1] == checksum(frame[1:-1])
    assert write_ack(bytes.fromhex("02 02 02 00 0D 11"), 13) == b""
    for bad in ("02 02 02 00 0C 10", "02 03 02 00 0D 12", "02 02 02 00 0D 12", "02 05 02 00 FF 06"):
        with pytest.raises(ProtocolError):
            write_ack(bytes.fromhex(bad), 13)


def test_verified_write_changes_only_the_field():
    sim, client, blocks = setup()
    before = dict(sim.blocks)
    entry = write_field(client, blocks[1], "l1_room_setpoint", "22.5", raw(blocks, "l1_room_setpoint"))
    assert entry["result"] == "verified" and entry["acknowledged"]
    assert (entry["old"], entry["new"], entry["new_raw"]) == ("21.5", "22.5", "00 e1")
    changed = [k for k in before if before[k] != sim.blocks[k]]
    assert changed == [13]
    diff = [i for i, (a, b) in enumerate(zip(before[13], sim.blocks[13])) if a != b]
    assert diff == [2]


@pytest.mark.parametrize("key,value,message", [
    ("l1_room_setpoint", "40", "range"), ("l1_room_setpoint", "22.3", "steps"),
    ("l1_room_setpoint", "nan", "number"), ("l1_room_setpoint", "abc", "number"),
    ("unmapped_route", "1", "not writable"), ("l1_supply_min", "58", "below maximum"),
    ("l1_curve_y5", "50", "rise"),
])
def test_refused_before_sending(key, value, message):
    sim, client, blocks = setup()
    before = dict(sim.blocks)
    expected = raw(blocks, key) if key in FIELDS else ""
    with pytest.raises(WriteRefused, match=message):
        write_field(client, blocks[1], key, value, expected)
    assert sim.blocks == before


def test_three_point_curve_ignores_the_unused_points():
    sim, client, blocks = setup()

    def write(key, value):
        return write_field(client, blocks[1], key, value, raw(sim.blocks, key))["result"]

    # As read from a 2.16 unit: three-point (byte 0 = 1), points 2 and 4 left over from five-point mode.
    sim.blocks[65] = bytes([1, 120, 50, 120, 28, 120]) + blocks[65][6:]
    assert [write(f"l1_curve_y{i}", v) for i, v in ((5, "18"), (3, "41"), (1, "45"))] == ["verified"] * 3
    assert sim.blocks[65][:6] == bytes([1, 45, 50, 41, 28, 18])
    with pytest.raises(WriteRefused, match="rise"):  # The points in use are still checked.
        write("l1_curve_y5", "42")
    with pytest.raises(WriteRefused, match="rise"):  # So is a change to an unused point.
        write("l1_curve_y2", "49")
    sim.blocks[65] = bytes([0]) + sim.blocks[65][1:]
    with pytest.raises(WriteRefused, match="rise"):  # A five-point curve uses all five.
        write("l1_curve_y1", "46")


def test_stale_value_and_other_device_refused():
    sim, client, blocks = setup()
    with pytest.raises(WriteRefused, match="changed since"):
        write_field(client, blocks[1], "dhw_setpoint", "50", "00 00")
    with pytest.raises(WriteRefused, match="different controller"):
        write_field(client, b"x" + blocks[1][1:], "dhw_setpoint", "50", raw(blocks, "dhw_setpoint"))


def test_lost_ack_is_settled_by_readback_and_ignored_write_reported():
    sim, client, blocks = setup()

    class Lost:
        read = client.read

        def write(self, address, payload):
            client.write(address, payload)
            raise TimeoutError("no ack")

    entry = write_field(Lost(), blocks[1], "l2_night_reduction", "3", raw(blocks, "l2_night_reduction"))
    assert entry["result"] == "verified" and not entry["acknowledged"]

    class Ignored:
        read = client.read

        def write(self, address, payload):
            return b""

    entry = write_field(Ignored(), blocks[1], "l2_night_reduction", "4", raw(sim.blocks, "l2_night_reduction"))
    assert entry["result"] == "not_applied"


def test_serial_write_is_sent_once():
    payload = bytes(31)
    port = Port(lambda req: b"")
    with patch("serial.Serial", return_value=port), patch("ouman_native.serial_client.sleep"), \
            patch("ouman_native.serial_client.usb_serial", return_value=None), \
            patch("ouman_native.serial_client.monotonic", side_effect=[0, 0, 0, 0, 10, 10, 10]):
        with Client("/dev/fake", strict=True) as client, pytest.raises(TimeoutError):
            client.write(13, payload)
    assert port.writes == [write_request(13, payload)]

    ok = Port(lambda req: bytes.fromhex("02 02 02 00 0D 11"))
    with patch("serial.Serial", return_value=ok), patch("ouman_native.serial_client.sleep"), \
            patch("ouman_native.serial_client.usb_serial", return_value=None):
        with Client("/dev/fake", strict=True) as client:
            client.write(13, payload)
            assert client.stats["writes"] == 1 and client.stats["alternate_status"] == 0


def test_monitor_demo_write_and_undo():
    preview, blocks, stamp = display.demo_blocks()
    monitor = Monitor(None, preview, True, writes=True, sim=(Simulated(blocks), stamp))
    key = "dhw_setpoint"
    entry = monitor.write(key, "50", raw(blocks, key))
    assert entry["result"] == "verified" and entry["simulated"]
    shown = {f["key"]: f["value"] for f in monitor.archive["view"]["fields"]}
    assert shown[key] == "50.0"
    undo = monitor.undo(entry["n"])
    assert undo["undo_of"] == entry["n"] and undo["new"] == entry["old"] == "58.0"
    with pytest.raises(WriteRefused, match="already undone"):
        monitor.undo(entry["n"])
    assert monitor.snapshot()["writes"]["journal"][0]["n"] == 2
    assert monitor.revision == 2


@pytest.mark.parametrize("key,original,value", [
    ("l1_supply_max", "64", "90"),       # 100 °C, above the limit for new values
    ("l1_room_setpoint", "00 d5", "22"),  # 21.3 °C, between the steps
    ("l1_curve_y5", "78", "18"),          # 120 °C, a rising curve point as read from a 2.16 unit
])
def test_undo_restores_what_the_controller_held(key, original, value):
    preview, blocks, stamp = display.demo_blocks()
    f, old = FIELDS[key], bytes.fromhex(original)
    blocks[f.id] = blocks[f.id][:f.offset] + old + blocks[f.id][f.offset + f.width:]
    sim = Simulated(blocks)
    monitor = Monitor(None, preview, True, writes=True, sim=(sim, stamp))
    entry = monitor.write(key, value, original)
    assert entry["result"] == "verified" and raw(sim.blocks, key) != original
    assert monitor.undo(entry["n"])["result"] == "verified"
    assert sim.blocks[f.id] == blocks[f.id]


def test_undo_checks_a_block_that_has_changed_since():
    preview, blocks, stamp = display.demo_blocks()
    sim = Simulated(blocks)
    monitor = Monitor(None, preview, True, writes=True, sim=(sim, stamp))
    low, high = FIELDS["l1_supply_min"], FIELDS["l1_supply_max"]
    for key, value in (("l1_supply_max", "40"), ("l1_supply_min", "20")):
        if raw(sim.blocks, key) != FIELDS[key].encode(value).hex(" "):
            monitor.write(key, value, raw(sim.blocks, key))
    entry = monitor.write("l1_supply_max", "70", raw(sim.blocks, "l1_supply_max"))
    monitor.write("l1_supply_min", "50", raw(sim.blocks, "l1_supply_min"))
    with pytest.raises(WriteRefused, match="below maximum"):
        monitor.undo(entry["n"])
    assert low.decode(bytes.fromhex(raw(sim.blocks, low.key))) == 50
    assert high.decode(bytes.fromhex(raw(sim.blocks, high.key))) == 70


def test_change_log_numbers_continue_and_a_missing_log_stops_the_write(tmp_path):
    path = tmp_path / "eh203-writes.jsonl"
    path.write_text('{"n": 6}\n{"n": 7, "key": "dhw')
    journal = Journal(path)
    assert journal.add(dict(key="dhw_setpoint"))["n"] == 7
    assert journal.get(7)["key"] == "dhw_setpoint"
    for unknown in (1, 6, 8, True, "7", None):
        with pytest.raises(WriteRefused, match="Unknown change"):
            journal.get(unknown)

    blocked = Journal(tmp_path)  # a folder cannot be opened as the log
    preview, blocks, stamp = display.demo_blocks()
    sim = Simulated(blocks)
    monitor = Monitor(None, preview, True, writes=True, sim=(sim, stamp))
    monitor.journal = blocked
    with pytest.raises(WriteRefused, match="change log cannot be written"):
        monitor.write("dhw_setpoint", "50", raw(blocks, "dhw_setpoint"))
    assert sim.blocks == blocks
    assert "log_error" in blocked.add(dict(key="dhw_setpoint"))  # never hides a finished write


def test_live_monitor_read_only_opt_out():
    monitor = Monitor("/dev/fake", None, True, writes=False)
    with pytest.raises(WriteRefused, match="--read-only"):
        monitor.write("l1_room_setpoint", "22", "00 d7")
    assert monitor.snapshot()["writes"]["enabled"] is False


def test_silent_reads_are_repeated_but_the_write_is_not():
    sim, client, blocks = setup()
    sent, silent = [], {"n": 0}

    class Flaky:
        def read(self, address):
            if silent["n"]:
                silent["n"] -= 1
                raise TimeoutError("quiet")
            return client.read(address)

        def write(self, address, payload):
            sent.append(payload)
            client.write(address, payload)
            silent["n"] = 3  # the controller goes quiet after storing

    entry = write_field(Flaky(), blocks[1], "dhw_setpoint", "55", raw(blocks, "dhw_setpoint"), sleep=lambda s: None)
    assert entry["result"] == "verified" and entry["read_retries"] == 3 and len(sent) == 1

    silent["n"] = 99
    with pytest.raises(WriteRefused, match="Nothing was sent"):
        write_field(Flaky(), blocks[1], "dhw_setpoint", "56", raw(sim.blocks, "dhw_setpoint"), sleep=lambda s: None)
    assert len(sent) == 1


def test_poll_overlapping_a_write_does_not_restore_the_old_value():
    """A poll that waited for the port while a write ran must not publish older blocks."""
    _, blocks, _ = display.demo_blocks()
    monitor = Monitor("/dev/fake", None, False)
    monitor.cache = dict(blocks)
    monitor.last_full = 10**9  # an incremental poll that reuses cached settings blocks
    newer = dict(blocks)
    newer[13] = bytes([0, 0, 0xDC]) + blocks[13][3:]

    def sample(port, previous, progress):
        # The write lands while this cycle runs; the cycle still has the old block 13.
        with monitor.lock:
            monitor.cache = newer
            monitor.revision += 1
        return dict(blocks), None, {}

    with patch("tools.eh203_panel.__main__.sample", side_effect=sample), \
            patch.object(Monitor, "port_present", return_value=True):
        monitor.poll()
    assert monitor.cache[13] == newer[13]
    assert monitor.state["view"] is None
    assert monitor.last_full == 0  # the next cycle rereads everything


def test_panel_cli_defaults_to_guarded_writes():
    from tools.eh203_panel.__main__ import make_parser

    parser = make_parser()
    assert parser.parse_args(["--port", "/dev/fake"]).allow_writes is True
    assert parser.parse_args(["--port", "/dev/fake", "--read-only"]).allow_writes is False
    assert parser.parse_args(["--port", "/dev/fake", "--allow-writes"]).allow_writes is True
    with pytest.raises(SystemExit):
        parser.parse_args(["--port", "/dev/fake", "--allow-writes", "--read-only"])
