"""Boot a temporary Home Assistant Core instance from the install ZIP, without hardware."""
import asyncio
from functools import reduce
import json
from operator import xor
from pathlib import Path
import socket
import sys
import tempfile
import time
from unittest.mock import patch
import zipfile


def frame(command, payload):
    payload = payload.replace(b"\x5c", b"\x5c\x5c")
    body = bytes((0, 0x20, command, len(payload))) + payload
    checksum = reduce(xor, body)
    return b"\x5c" + body + bytes([0xc5 if checksum == 0x5c else checksum])


async def check(root):
    from homeassistant import bootstrap, config_entries, core, loader
    from homeassistant.const import __version__

    hass = core.HomeAssistant(str(root))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    try:
        assert await bootstrap.async_from_config_dict({}, hass)
        await hass.async_start()
        flow = hass.config_entries.flow
        covered = set()

        async def start(profile):
            result = await flow.async_init("open_hvac", context={"source": "user"})
            assert result["step_id"] == "user", result
            result = await flow.async_configure(result["flow_id"], {"profile": profile})
            assert result["step_id"] == "connection", result
            return result["flow_id"]

        async def add(profile, values):
            result = await flow.async_configure(await start(profile), values)
            if result.get("step_id") == "setpoints":
                result = await flow.async_configure(result["flow_id"], {"allow_writes": False})
            assert result["type"] == "create_entry", result
            entry = result["result"]
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
            covered.add(profile)
            return entry

        async def monitor(profile, values, key, expected):
            entry = await add(profile, values)
            point = entry.runtime_data.data[key]
            assert point.value == expected, (profile, point)
            assert not hass.states.async_all("number")
            assert await hass.config_entries.async_unload(entry.entry_id)

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        data = {"host": "127.0.0.1", "port": port, "assume_f1355": False}
        entry = await add("f1355", data)
        duplicate = await flow.async_configure(await start("f1355"), data)
        assert duplicate["reason"] == "already_configured", duplicate
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            table = b"\x44\x9c\xce\xff" + (43435).to_bytes(2, "little") + b"\x01\x00"
            sender.sendto(frame(0x6d, b"\x01\x12\x34F1355-28") + frame(0x68, table),
                          ("127.0.0.1", port))
            await asyncio.sleep(.2)
        await hass.async_block_till_done()
        assert any(s.state == "-5.0" for s in hass.states.async_all("sensor"))
        assert len([s for s in hass.states.async_all("binary_sensor") if s.state == "on"]) >= 2
        assert await hass.config_entries.async_unload(entry.entry_id)
        await asyncio.sleep(0)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", port))
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second:
                # The unloaded entry still owns its configured port.
                second.bind(("127.0.0.1", 0))
                port = second.getsockname()[1]

        entry = await add("f1345", {"host": "127.0.0.1", "port": port})
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            packet = {"model": "F1345", "time": time.time(), "values": {"40004": 4.5}}
            sender.sendto(json.dumps(packet).encode(), ("127.0.0.1", port))
            packet["time"] -= 20
            packet["values"]["40004"] = 2.5
            sender.sendto(json.dumps(packet).encode(), ("127.0.0.1", port))
            await asyncio.sleep(.2)
        await hass.async_block_till_done()
        assert any(s.state == "4.5" for s in hass.states.async_all("sensor"))
        assert await hass.config_entries.async_unload(entry.entry_id)

        from custom_components.open_hvac import ouman
        from custom_components.open_hvac.profiles import PROFILES

        with patch.object(ouman.OumanUSB, "measurements", return_value=[(2, "C")] * 28):
            await monitor("eh800", {"device": "/dev/fake-eh800"}, "measurement_1", 2)
        path = Path(__file__).resolve().parents[2] / "tests/fixtures/ouman_eh201v/frames.json"
        fixture = await hass.async_add_executor_job(path.read_text)
        frames = {f["id"]: bytes.fromhex(f["rx"])[5:-1] for f in json.loads(fixture)["frames"]
                  if f["status_byte"] == 6}
        with patch.object(ouman.SerialClient, "read", side_effect=frames.__getitem__):
            await monitor("eh201v", {"device": "/dev/fake-eh201v"}, "dhw_valve_position", 30)
        path = path.parents[1] / "ouman_eh203/physical_218.json"
        fixture = await hass.async_add_executor_job(path.read_text)

        def replay_eh203(client, address):
            return client.response_decoder(replies[address], address)

        replies = {r["id"]: bytes.fromhex(r["rx"]) for r in json.loads(fixture)["frames"]}
        with patch.object(ouman.SerialClient, "read", replay_eh203):
            entry = await add("eh203_native", {"device": "/dev/fake-eh203"})
            points = entry.runtime_data.data
            assert points["outdoor"].value == 2.6
            assert points["message_hint"].binary and points["message_hint"].value is True
            assert any("message_hint" in s.entity_id and s.state == "on"
                       for s in hass.states.async_all("binary_sensor"))
            assert not hass.states.async_all("number")
            assert await hass.config_entries.async_unload(entry.entry_id)
        with patch.object(ouman.c203_rtu, "Reader") as reader:
            bus = reader.return_value.__enter__.return_value
            bus.read.side_effect = lambda offset, n: [1] if n == 1 else [0, 210]
            await monitor("c203_rtu", {"device": "/dev/fake-rtu"}, "outdoor", 21)
            bus.write.assert_not_called()
        with patch.object(ouman.c203_usb, "Session") as session:
            usb = session.return_value.__enter__.return_value
            usb.struct.side_effect = lambda obj, prop: {
                "value": {28: "C203", 12: "1.5.4"}.get(prop, 1), "flags": 0}
            await monitor("c203_usb", {"device": "/dev/fake-c203"}, "h1_supply", 1)
            with patch.object(ouman.s203_usb, "Console") as console:
                console.return_value.cmd.side_effect = {
                    "GETVALUE 1 28": "S203 16M", "GETVALUE 1 12": "3.0.10"}.__getitem__
                console.return_value.get.side_effect = lambda obj, prop: {
                    "object": obj, "property": prop, "value": "1.000", "flag": 0}
                await monitor("s203_usb", {"device": "/dev/fake-s203"}, "h1_supply", 1)
        with patch.object(ouman, "tcp_client") as build:
            bus = build.return_value
            bus.read.return_value = [4]
            masks = {"active": 4, "unacknowledged": 2, "priority": 24, "group": 224}
            doc = {"schema_version": 1, "identity": {"application": "Test", "firmware": "1", "model": "Ouflex"},
                   "points": [{"key": "alarm", "name": "Alarm", "address_base": 1, "address": 5,
                               "kind": "u16", "entity": "alarm", "metadata": {"alarm_masks": masks}}]}
            entry = await add("ouflex", {"host": "ouflex.local", "map_json": json.dumps(doc)})
            assert any(s.state == "on" for s in hass.states.async_all("binary_sensor"))
            assert await hass.config_entries.async_unload(entry.entry_id)
            bus.read.side_effect = lambda offset, n, fc: [0 if offset == 400 else 210]
            for unit, (model, version, key) in enumerate((
                    ("EH-201/V", "1.28", "dhw_target"), ("EH-201/L", "1.44", "l1_room_target"),
                    ("EH-203", "2.18c", "l1_room_target"), ("S203", "3.0.10", "l1_room_target")), 3):
                await monitor(model, {"host": "controller.local", "unit_id": unit, "firmware": version},
                              key, 21)
            bus.write.assert_not_called()
        words = {817: 213, 904: 216}
        with patch.object(ouman, "tcp_client") as build:
            bus = build.return_value
            bus.read.side_effect = lambda offset, count, function: [words.get(offset, 10)]
            bus.write.side_effect = lambda offset, values, function: words.update({offset: values[0]})
            retry = await start("C203")
            invalid = await flow.async_configure(retry, {"host": "controller.local",
                                                        "firmware": "1.5.4", "unit_id": 2})
            assert invalid["errors"]["base"] == "invalid_config", invalid
            assert not bus.read.called
            retry_result = await flow.async_configure(retry, {"host": "controller.local",
                                                             "firmware": "3.0.10", "unit_id": 2})
            assert retry_result["step_id"] == "setpoints", retry_result
            retry_result = await flow.async_configure(retry_result["flow_id"], {"allow_writes": False})
            assert retry_result["type"] == "create_entry", retry_result
            await hass.async_block_till_done()
            readonly = retry_result["result"]
            assert readonly.state == config_entries.ConfigEntryState.LOADED
            covered.add("C203")
            assert not hass.states.async_all("number")
            assert await hass.config_entries.async_unload(readonly.entry_id)
            setup = await flow.async_configure(await start("A203"),
                {"host": "controller.local", "port": 502, "unit_id": 1, "firmware": "2.0.2"})
            assert setup["step_id"] == "setpoints", setup
            assert next(k for k in setup["data_schema"].schema if k.schema == "allow_writes").default() is True
            confirm = {"allow_writes": True, "confirmed": True, "panel_value": 21.3}
            for bad, reason in (({"confirmed": False}, "confirm_panel"), ({"panel_value": 19}, "panel_mismatch")):
                result = await flow.async_configure(setup["flow_id"], {**confirm, **bad})
                assert result["errors"]["base"] == reason, result
            assert not hass.states.async_all("number")
            result = await flow.async_configure(setup["flow_id"], confirm)
            assert result["type"] == "create_entry", result
            entry = result["result"]
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED
            assert entry.options["allow_writes"] is True
            covered.add("A203")
            options = hass.config_entries.options
            assert not bus.write.called
            numbers = hass.states.async_all("number")
            assert len(numbers) == 2, numbers
            target = next(n for n in numbers if float(n.state) == 21.3)
            await hass.services.async_call("number", "set_value",
                                           {"entity_id": target.entity_id, "value": 21.4}, blocking=True)
            assert bus.write.call_count == 1 and words[817] == 214
            assert float(hass.states.get(target.entity_id).state) == 21.4
            setup = await options.async_init(entry.entry_id)
            result = await options.async_configure(setup["flow_id"], {"allow_writes": False})
            assert result["type"] == "create_entry", result
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
            assert entry.options["allow_writes"] is False
            assert not any(p.setting for p in entry.runtime_data.data.values())
            # HA retains registered but unloaded entities as unavailable.
            numbers = hass.states.async_all("number")
            assert all(s.state == "unavailable" for s in numbers), numbers
            assert any(s.state == "21.4" for s in hass.states.async_all("sensor"))
            from homeassistant.exceptions import HomeAssistantError
            try:
                await entry.runtime_data.async_write("l1_room_target", 22)
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("Write accepted after disabling controls")
            assert bus.write.call_count == 1
            assert await hass.config_entries.async_unload(entry.entry_id)
        assert covered == set(PROFILES), set(PROFILES) - covered
        print(f"Home Assistant {__version__}: all {len(covered)} profiles, UDP, duplicate, options, write and unload passed")
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(sys.argv[1]) as archive:
            archive.extractall(tmp)
        folder = next(Path(tmp).glob("*/custom_components")).parent
        sys.path.insert(0, str(folder))
        asyncio.run(check(folder))
