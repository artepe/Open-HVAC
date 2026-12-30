"""Exercise the actual Advanced ZIP. All controller conversations here are simulated."""
import importlib
import json
import subprocess
import sys
import types
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from tools.advanced import console, mango, points
from tools.release.build_releases import build, tracked


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("advanced")
    archive = build("advanced", tmp, tracked())
    with ZipFile(archive) as package:
        package.extractall(tmp)
    return tmp / archive.stem


@pytest.fixture(scope="module")
def ouman(unpacked):
    # Load the real packaged drivers without starting Home Assistant or using its standard edition.
    package = types.ModuleType("advanced_ha")
    package.__path__ = [str(unpacked / "custom_components/open_hvac")]
    sys.modules[package.__name__] = package
    try:
        yield importlib.import_module("advanced_ha.ouman")
    finally:
        for name in tuple(sys.modules):
            if name == package.__name__ or name.startswith(package.__name__ + "."):
                del sys.modules[name]


def test_distribution(unpacked, ouman):
    assert set(ouman.SERIAL_SETTINGS) == {"c203_usb", "s203_usb", "c203_rtu"}
    assert len(ouman.CONTROLLABLE) == 12
    assert (unpacked / "docs/ADVANCED_FI.md").is_file()
    assert len(list((unpacked / "guides").glob("*.pdf"))) == 20
    assert not list(unpacked.rglob("*.whl"))
    assert not list(unpacked.rglob("*.xml"))
    assert not list(unpacked.rglob("ouflex_loader.py"))
    assert not list(unpacked.rglob("nibe_f1345.json"))
    assert not list(unpacked.rglob("c203.json"))
    assert [p.name for p in (unpacked / "custom_components").iterdir()] == ["open_hvac"]


def test_incomplete_advanced_package_fails(tmp_path):
    with pytest.raises(ValueError, match="studio.html"):
        build("advanced", tmp_path, [p for p in tracked() if p != "tools/advanced/studio.html"])
    assert not list(tmp_path.iterdir())


def run(unpacked, *argv):
    return subprocess.run([sys.executable, "-B", "advanced.py", *argv], cwd=unpacked, check=True,
                          capture_output=True, encoding="utf-8", timeout=30).stdout


def test_extracted_commands(unpacked, tmp_path):
    for command in ("studio", "ouflex", "plant", "compiler", "points", "eh203", "eh800", "eh800-l1", "eh800-display", "eh800-pi", "eh800-verify",
                    "mango", "airfi", "c203", "s203",
                    "f1345", "f1355", "nibe", "thermia", "daikin", "fidelix", "desk"):
        run(unpacked, command, "--help")
    assert len(run(unpacked, "s203", "list").splitlines()) == 302
    run(unpacked, "ouflex", "check", "docs/ouman/ouflex/compiler/three-circuits.json")
    run(unpacked, "compiler", "simulate", "docs/ouman/ouflex/compiler/internal-sum.json")
    run(unpacked, "plant", "docs/ouman/ouflex/compiler/three-circuits.json", "--minutes", "1")
    run(unpacked, "desk", "--example", "--out", str(tmp_path / "demo.html"))
    assert (tmp_path / "demo.html").stat().st_size > 10000


@pytest.mark.parametrize("args", [
    "s203 set 387 --value 20 --expect 21",
    "s203 set 387 --value 20 --expect 21 --confirm C203-1.5.4",
    "s203 set 387 --value nan --expect 21 --confirm S203-16M-3.0.10",
    "f1345 read 1 --wheel demo --value 3",
    "c203 set 1 --maps demo --port demo --rtu-unit 0 --expect 21 --value 20 --confirm C203-1.5.4",
])
def test_command_requires_valid_arguments(args):
    with pytest.raises(SystemExit):
        console.parse(args.split())


@pytest.fixture
def connection(tmp_path):
    return dict(device="mock", unit_id=7, bridge=False, allow_writes=True, journal=str(tmp_path / "log"))


@pytest.mark.parametrize("value", [4, 51, 21, 21.01, float("nan"), True, None, "20"])
def test_room_change_rejects_bad_target_before_open(ouman, connection, value):
    with patch.object(ouman.c203_usb, "Session") as port:
        with pytest.raises(ValueError):
            ouman.write(dict(connection, profile="c203_usb"), "h1_room", value, 21)
        port.assert_not_called()


@pytest.mark.parametrize("problem", ["none", "stale", "model", "firmware", "inactive", "permission", "journal"])
def test_mini_usb_preconditions(ouman, connection, tmp_path, problem):
    connection.update(profile="c203_usb", allow_writes=problem != "permission")
    if problem == "journal":
        connection["journal"] = str(tmp_path)
    values = {(1, 28): "C203" if problem != "model" else "S203",
              (1, 12): "1.5.4" if problem != "firmware" else "1.0",
              (245, 85): int(problem != "inactive"), (345, 85): 20 if problem == "stale" else 21}

    def change(command):
        assert command == "SETVALUE 345 85 21.5"
        values[345, 85] = 21.5
        return ["OK"]

    with patch.object(ouman.c203_usb, "Session") as opened:
        session = opened.return_value.__enter__.return_value
        session.struct.side_effect = lambda obj, prop: dict(flags=0, value=values[obj, prop])
        session.command.side_effect = change
        if problem != "none":
            with pytest.raises((ValueError, OSError)):
                ouman.write(connection, "h1_room", 21.5, 21)
            session.command.assert_not_called()
        else:
            assert ouman.write(connection, "h1_room", 21.5, 21) == 21.5
            session.command.assert_called_once()
            assert [json.loads(row)["phase"] for row in (tmp_path / "log").read_text().splitlines()] == [
                "attempt", "confirmed"]


def test_s203_h2_usb(ouman, connection):
    values = {274: 1, 468: 21}
    sent = []

    def command(cmd):
        if cmd.startswith("SETVALUE"):
            sent.append(cmd)
            values[468] = 21.5
            return "OK"
        return {"GETVALUE 1 28": "S203 16M", "GETVALUE 1 12": "3.0.10"}[cmd]

    with patch.object(ouman.c203_usb, "Session"), patch.object(ouman.s203_usb, "Console") as opened:
        panel = opened.return_value
        panel.cmd.side_effect = command
        panel.get.side_effect = lambda obj, prop: dict(value=values[obj])
        assert ouman.write(dict(connection, profile="s203_usb"), "h2_room", 21.5, 21) == 21.5
        assert sent == ["SETVALUE 468 85 21.5"]


@pytest.mark.parametrize("after", [210, 215])
def test_rtu_no_retry_after_lost_ack(ouman, connection, after):
    with patch.object(ouman.c203_rtu, "Reader") as opened:
        bus = opened.return_value.__enter__.return_value
        bus.read.side_effect = [[1], [0, 210], [0, after]]
        bus.write.side_effect = OSError("lost ack")
        connection.update(profile="c203_rtu")
        if after == 215:
            assert ouman.write(connection, "h1_room", 21.5, 21) == 21.5
        else:
            with pytest.raises(OSError, match="Readback"):
                ouman.write(connection, "h1_room", 21.5, 21)
        bus.write.assert_called_once_with(1000, [0, 215])
        assert opened.call_args.args[1] == 7


class Bus:
    host, port, unit = "test.invalid", 502, 1

    def __init__(self):
        self.events = []
        self.audit = self.events.append
        self.registers = {10: 33, 20: 210}
        self.sent = []
        self.revision = "1.0"
        self.accept = True

    def identify(self):
        return {"objects": {"0": "Ouman", "1": "Ouflex A", "2": self.revision}}

    def read(self, address, count, function, **kw):
        assert count == 1 and function == 3
        return [self.registers[address]]

    def write(self, address, words, function, **kw):
        self.sent.append((address, words, function))
        if self.accept:
            self.registers[address] = words[0]


@pytest.fixture
def site():
    identity = dict(model="Ouflex A", firmware="1.0", application="TestProject")
    marker = dict(key="app", name="Application", address=10, address_base=0, kind="u16",
                  source="simulation", metadata={"operation": "application_id"})
    target = dict(key="room", name="Room", address=20, address_base=0, kind="s16", decimals=1,
                  source="simulation", access="RW", entity="number", minimum=15, maximum=25,
                  metadata={"operation": "value", "write_authorized": True})
    doc, rows = points.read_map(json.dumps(dict(schema_version=1, identity=identity, points=[marker, target])))
    policy = dict(identity=identity, map_sha256=points.pointmap.map_digest(doc),
                  application_guard=dict(key="app", value=33),
                  points={"room": dict(documentation="test", reviewed_by="test", physically_verified=True)})
    return Bus(), doc, rows, policy, "room"


def test_point_map_and_readback(site, tmp_path):
    bus = site[0]
    assert points.transact(*site) == 21 and bus.sent == []
    path = tmp_path / "audit.jsonl"
    bus.audit = points.journal(path)
    assert points.transact(*site, expected=21, value=21.5, confirm="TestProject") == 21.5
    assert bus.sent == [(20, [215], 16)]
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert [e["phase"] for e in records] == ["intent", "original", "write", "write_confirmed"]
    assert bus.host not in path.read_text()


@pytest.mark.parametrize("problem", ["version", "marker", "stale", "missing", "hash", "review", "verification",
                                     "unauthorized", "application", "bounds", "precision", "audit", "changed"])
def test_point_write_denied(site, problem):
    bus, doc, rows, policy, key = site
    if problem == "version":
        bus.revision = "2.0"
    if problem == "marker":
        bus.registers[10] = 34
    if problem == "hash":
        policy.pop("map_sha256")
    if problem == "review":
        policy["points"][key]["reviewed_by"] = " "
    if problem == "verification":
        policy["points"][key]["physically_verified"] = False
    if problem == "unauthorized":
        doc["points"][1]["metadata"]["write_authorized"] = False
        doc, rows = points.read_map(json.dumps(doc))
        policy["map_sha256"] = points.pointmap.map_digest(doc)
    if problem == "audit":
        bus.audit = None
    if problem == "changed":
        bus.audit = lambda row: bus.registers.update({10: 44})
    with pytest.raises(ValueError):
        points.transact(bus, doc, rows, policy, key, expected={"stale": 20, "missing": None}.get(problem, 21),
                        value={"bounds": 26, "precision": 21.54}.get(problem, 21.5),
                        confirm="" if problem == "application" else "TestProject")
    assert not bus.sent


def test_point_mismatch_does_not_repeat(site):
    site[0].accept = False
    with pytest.raises(ValueError, match="read-back mismatch"):
        points.transact(*site, expected=21, value=21.5, confirm="TestProject")
    assert len(site[0].sent) == 1


def test_overlapping_and_ambiguous_points(site):
    doc = site[1]
    doc["points"][1]["address"] = 10
    with pytest.raises(ValueError, match="Overlapping"):
        points.read_map(json.dumps(doc))
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        points.read_map('{"points":[],"points":[]}')


@pytest.mark.parametrize("problem", ["none", "firmware", "absent", "login", "live", "catalog", "stale", "mismatch"])
def test_eh800b_uses_live_and_static_limits(problem):
    pid = {"login": 401, "absent": 999}.get(problem, 81)
    args = console.parse(["eh800", "set", str(pid), "--port", "mock", "--value", "215", "--expect", "210",
                          "--confirm", "EH-800B-3.1.3"])
    name = "L1_HUONEASETUSARVO"
    service = Mock()
    dev = service._dev.return_value
    dev.info.return_value = {"devinfo": "EH-800B V3.1.2" if problem == "firmware" else "EH-800B V3.1.3"}
    service._parse_catalog.return_value = [
        dict(id=x, kind="setting", raw_name=name, min=100, max=211 if problem == "catalog" else 500)
        for x in (81, 401)]
    dev.get_property.return_value = dict(name=name, id=81, min=0, max=211 if problem == "live" else 950,
                                         value=209 if problem == "stale" else 210)
    service._write_property.return_value = dict(name=name, result="ok", readback=215)
    if problem == "none":
        assert console.eh800_settings(args, service) == 215
        assert service._write_property.call_args.args[1]["max"] == 500
        service._write_property.assert_called_once()
    else:
        if problem == "mismatch":
            dev.get_property.return_value["name"] = "L2_HUONEASETUSARVO"
        with pytest.raises(ValueError):
            console.eh800_settings(args, service)
        service._write_property.assert_not_called()
        if problem in ("absent", "login", "firmware"):
            dev.get_property.assert_not_called()


@pytest.mark.parametrize("url", ["http://test.invalid", "https://user@test.invalid", "https://test.invalid/path",
                                 "https://test.invalid?x=y", "file:///test"])
def test_mango_only_ha_origin(url):
    with pytest.raises(ValueError):
        mango.endpoint(url)


@pytest.mark.parametrize("key,old,new,attrs,action", [
    ("number.mango_adaptive_target", "21.0", "21.5", dict(min=10, max=25, step=0.5), "number/set_value"),
    ("select.mango_adaptive_mode", "Auto", "Monitor", dict(options=["Auto", "Monitor"]), "select/select_option"),
    ("switch.mango_adaptive_enabled", "on", "off", {}, "switch/turn_off"),
    ("number.mango_tuya_local_room_raw", "20", "21",
     dict(min=15, max=25, step=1, parameter_group=0, parameter_id="demo",
          communication_state="connected", data_received_at=100), "number/set_value"),
])
def test_mango_command_reads_back_once(key, old, new, attrs, action):
    before = dict(entity_id=key, state=old, attributes=attrs)
    after = dict(entity_id=key, state=new, attributes=dict(attrs, data_received_at=101))
    request = Mock(side_effect=[before, before, [], after])
    phases = []
    assert mango.change(request, key, old, new, phases.append) == new
    assert phases == ["attempt", "readback"]
    assert request.call_args_list[2].args[0] == "services/" + action
    assert len([c for c in request.call_args_list if len(c.args) == 2]) == 1


@pytest.mark.parametrize("problem", ["stale", "protected", "group", "offline", "button", "other", "step", "range",
                                     "timestamp", "mismatch"])
def test_mango_rejects_unverified_change(problem):
    key = dict(protected="number.mango_tuya_local_protect_raw", button="button.mango_adaptive_restore",
               other="number.someone_else").get(problem, "number.mango_tuya_local_room_raw")
    attr = dict(min=15, max=25, step=2 if problem == "step" else 1, parameter_group=9 if problem == "group" else 0,
                parameter_id="demo", data_received_at=0 if problem == "timestamp" else 100,
                communication_state="offline" if problem == "offline" else "connected")
    row = dict(entity_id=key, state="19" if problem == "stale" else "21", attributes=attr)
    request = Mock(side_effect=[row, dict(row, state="20")])
    with pytest.raises(ValueError):
        mango.change(request, key, "21", "26" if problem == "range" else "22", lambda phase: None)
    assert not any(len(c.args) == 2 for c in request.call_args_list)
