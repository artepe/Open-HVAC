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

        async def start(profile):
            result = await flow.async_init("open_hvac", context={"source": "user"})
            assert result["step_id"] == "user", result
            result = await flow.async_configure(result["flow_id"], {"profile": profile})
            assert result["step_id"] == "connection", result
            return result["flow_id"]

        async def add(profile, values):
            result = await flow.async_configure(await start(profile), values)
            assert result["type"] == "create_entry", result
            entry = result["result"]
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
            return entry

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
            await asyncio.sleep(.2)
        await hass.async_block_till_done()
        assert any(s.state == "4.5" for s in hass.states.async_all("sensor"))
        assert await hass.config_entries.async_unload(entry.entry_id)

        from custom_components.open_hvac import ouman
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
            assert retry_result["type"] == "create_entry", retry_result
            await hass.async_block_till_done()
            readonly = retry_result["result"]
            assert readonly.state == config_entries.ConfigEntryState.LOADED
            assert not hass.states.async_all("number")
            assert await hass.config_entries.async_unload(readonly.entry_id)
            entry = await add("A203", {"host": "controller.local", "port": 502, "unit_id": 1,
                                       "firmware": "2.0.2", "allow_writes": True})
            assert not bus.write.called
            numbers = hass.states.async_all("number")
            assert len(numbers) == 2, numbers
            target = next(n for n in numbers if float(n.state) == 21.3)
            await hass.services.async_call("number", "set_value",
                                           {"entity_id": target.entity_id, "value": 21.4}, blocking=True)
            assert bus.write.call_count == 1 and words[817] == 214
            assert float(hass.states.get(target.entity_id).state) == 21.4
            assert await hass.config_entries.async_unload(entry.entry_id)
        print(f"Home Assistant {__version__}: setup, UDP, duplicate, Modbus, write and unload passed")
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(sys.argv[1]) as archive:
            archive.extractall(tmp)
        folder = next(Path(tmp).glob("*/custom_components")).parent
        sys.path.insert(0, str(folder))
        asyncio.run(check(folder))
