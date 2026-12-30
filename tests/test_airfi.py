"""Offline Airfi tests. All words are synthetic except the supported version tuple."""
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from tools.airfi import airfi


class Fan:
    def __init__(self):
        self.input = {1: 150, 2: 302, 3: 250, 4: 65491, 5: 65535, 6: 219,
                      7: 67, 8: 167, 23: 35, 24: 3, 28: 175}
        self.holding = {1: 3, 47: 22, 48: 9, 49: 5, 50: 14}
        self.holding.update({35+i: v for i, v in enumerate([30, 40, 50, 60, 75, 35, 45, 55, 65, 80])})
        self.calls = []
        self.writes = []

    def read(self, address, count, function):
        self.calls.append((function, address, count))
        words = {3: self.holding, 4: self.input}[function]
        return [words.get(n, 0) for n in range(address, address+count)]

    def write(self, address, values, function):
        assert function == 6 and len(values) == 1
        self.writes.append((address, values[0]))
        self.holding[address] = values[0]
        if address == 1:
            self.input[24] = values[0]


def test_snapshot():
    fan = Fan()
    fan.input[32] = 4
    data = airfi.snapshot(fan)
    assert fan.calls[0] == (4, 1, 8)
    assert data["outdoor"] == -4.5 and data["supply"] == 16.7
    assert data["target"] == 17.5 and data["humidity"] == 35
    assert data["damper_fault"] and data["bypass_minimum"] == 9
    assert data["supply_3"] == 50 and data["extract_3"] == 55
    assert set(data) == set(airfi.FLAGS) | set(airfi.TEMPERATURES) | set(airfi.PRESETS) | set(airfi.OTHER)
    assert not fan.writes


@pytest.mark.parametrize("level", [1, 2, 4, 5])
def test_one_fan_write(level):
    fan = Fan()
    with patch.object(airfi.time, "sleep"):
        assert airfi.change(fan, "fan_level", level, expected=3, confirmed=True) == level
    assert fan.writes == [(1, level)]
    assert fan.calls[-2:] == [(3, 1, 1), (4, 24, 1)]


@pytest.mark.parametrize("value", [0, 6, 2.5, True, "2", None])
def test_invalid_level_no_io(value):
    fan = Fan()
    with pytest.raises(ValueError):
        airfi.change(fan, "fan_level", value, expected=3, confirmed=True)
    assert not fan.calls and not fan.writes


@pytest.mark.parametrize("key", list(airfi.PRESETS))
def test_preset(key):
    fan, backups = Fan(), []
    address = (35 if key.startswith("supply") else 40) + int(key[-1]) - 1
    old = fan.holding[address]
    with patch.object(airfi.time, "sleep"):
        airfi.change(fan, key, old+1, expected=old, confirmed=True, backup=backups.append)
    assert fan.writes == [(address, old+1)]
    assert len(backups[0]) == 10 and backups[0][key] == old
    assert fan.calls[-1] == (3, 35, 11)


@pytest.mark.parametrize("table,address,value", [
    ("input", 1, 151), ("input", 2, 301), ("input", 3, 251),
    ("input", 15, 1), ("input", 16, 1), ("input", 17, 1), ("input", 18, 1),
    ("input", 19, 1), ("input", 26, 1), ("input", 32, 4), ("input", 39, 1),
    ("input", 40, 1), ("holding", 1, 4), ("holding", 2, 2), ("holding", 9, 1),
    ("input", 23, 24), ("input", 23, 101), ("input", 25, 1), ("input", 35, 9),
    ("input", 36, 1), ("input", 37, 2), ("holding", 3, 1), ("holding", 12, 1),
])
def test_blocked(table, address, value):
    fan = Fan()
    getattr(fan, table)[address] = value
    with pytest.raises(ValueError):
        airfi.change(fan, "fan_level", 2, expected=3, confirmed=True)
    assert not fan.writes


def test_preset_guards():
    fan = Fan()
    for key, new, old, confirmed, backup in [
        ("direct", 2, 3, True, None), ("fan_level", 2, 3, False, None),
        ("fan_level", 2, 4, True, None), ("extract_2", 46, 45, True, None),
        ("supply_1", 24, 30, True, Mock()), ("supply_1", 80, 30, True, Mock()),
        ("supply_5", 45, 75, True, Mock()),
    ]:
        with pytest.raises(ValueError):
            airfi.change(fan, key, new, expected=old, confirmed=confirmed, backup=backup)
    fan.holding[45] = 1
    with pytest.raises(ValueError):
        airfi.change(fan, "supply_3", 51, expected=50, confirmed=True, backup=Mock())
    assert not fan.writes


def test_readback_never_retries():
    fan = Fan()
    fan.write = Mock()
    with patch.object(airfi.time, "sleep"), pytest.raises(ValueError, match="readback"):
        airfi.change(fan, "fan_level", 4, expected=3, confirmed=True)
    fan.write.assert_called_once_with(1, [4], 6)


@pytest.mark.parametrize("table,address,value", [
    ("holding", 45, 1), ("holding", 39, 50), ("holding", 44, 99),
    ("input", 17, 1), ("input", 2, 303), ("input", 24, 4),
])
def test_changes_during_backup_abort_write(table, address, value):
    fan = Fan()

    def save(values):
        getattr(fan, table)[address] = value

    with pytest.raises(ValueError):
        airfi.change(fan, "supply_3", 51, expected=50, confirmed=True, backup=save)
    assert not fan.writes


def test_unexpected_second_preset_change_fails_readback():
    fan = Fan()
    with patch.object(airfi.time, "sleep", side_effect=lambda _: fan.holding.update({44: 81})):
        with pytest.raises(ValueError, match="readback"):
            airfi.change(fan, "supply_3", 51, expected=50, confirmed=True, backup=Mock())
    assert fan.writes == [(37, 51)]


def test_cli_default_is_read_only(capsys):
    from tools.airfi import __main__ as cli
    device = Fan()
    with patch.object(cli, "Client", return_value=device), patch("sys.argv", ["airfi", "example.invalid"]):
        cli.main()
    assert json.loads(capsys.readouterr().out)["fan_level"] == 3
    assert not device.writes


def test_cli_checks_request_again_after_delay(capsys):
    from tools.airfi import __main__ as cli
    fan = Fan()

    def override(delay):
        if delay == 12:
            fan.holding[1] = 3  # Actual level still matches, request has already changed.

    args = ["airfi", "example.invalid", "--set", "fan_level", "--expected", "3", "--value", "4", "--confirm"]
    with patch.object(cli, "Client", return_value=fan), patch("sys.argv", args), \
            patch.object(cli.time, "sleep", side_effect=override), pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2 and "No retry" in capsys.readouterr().err
    assert fan.writes == [(1, 4)]


def test_cli_preset_backup_is_private_and_never_replaced(tmp_path, capsys):
    from tools.airfi import __main__ as cli
    fan = Fan()
    args = ["airfi", "example.invalid", "--set", "extract_3", "--expected", "55", "--value", "56",
            "--confirm", "--backup"]
    path = tmp_path / "original.json"
    with patch.object(cli, "Client", return_value=fan), patch.object(cli.time, "sleep"):
        with patch("sys.argv", args + [str(Path(__file__).resolve().with_suffix(".json"))]), \
                pytest.raises(SystemExit):
            cli.main()
        assert "outside" in capsys.readouterr().err and not fan.calls
        path.write_text("existing")
        with patch("sys.argv", args + [str(path)]), pytest.raises(SystemExit):
            cli.main()
        assert path.read_text() == "existing" and not fan.writes
        fresh = tmp_path / "new.json"
        with patch("sys.argv", args + [str(fresh)]):
            cli.main()
    saved = json.loads(fresh.read_text())
    assert fresh.stat().st_mode & 0o077 == 0
    assert set(saved) == set(airfi.PRESETS) and saved["extract_3"] == 55
    assert fan.writes == [(42, 56)]
