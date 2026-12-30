"""Boot a temporary Home Assistant Core instance from the install ZIPs, without hardware.

usage: python tools/release/check_ha.py HOME_ASSISTANT.zip [OUFLEX.zip EH800B.zip]
       python tools/release/check_ha.py --marketplace MARKETPLACE_GITHUB_SOURCE.zip
"""
import asyncio
from contextlib import contextmanager
from functools import reduce
import importlib.util
import json
import logging
from operator import xor
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def frame(command, payload):
    payload = payload.replace(b"\x5c", b"\x5c\x5c")
    body = bytes((0, 0x20, command, len(payload))) + payload
    checksum = reduce(xor, body)
    return b"\x5c" + body + bytes([0xc5 if checksum == 0x5c else checksum])


class Complaints(logging.Handler):
    """Warnings and errors that Home Assistant logs about these integrations."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.found = []

    def emit(self, record):
        text = self.format(record)
        if re.search("open_hvac|ouman_", record.name + text) and "has not been tested by Home Assistant" not in text:
            self.found.append(f"{record.levelname} {record.name}: {text}")


async def boot(root, config):
    from homeassistant import bootstrap, core, loader

    hass = core.HomeAssistant(str(root))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    assert await bootstrap.async_from_config_dict(config, hass)
    await hass.async_start()
    await hass.async_block_till_done()
    return hass


def simulated_eh800(ouman):
    """Replace the serial port of an EH-800 driver. Returns the settings that it then changes."""
    settings = {pid: low for pid, _, low, *_ in ouman.PROPS}

    def write(self, pid, value, expected):
        assert settings[pid] == expected
        settings[pid] = value
        return pid, "", 0, 0, value

    units = ["dig" if i == 28 else "%" if i in (15, 16, 25, 26) else "C" for i in range(1, 29)]
    return settings, patch.multiple(
        ouman.OumanUSB, property=write, measurements=lambda self: [(20.5, unit) for unit in units],
        get_property=lambda self, pid: (pid, "", 0, 0, settings[pid]))


def ouflex_document():
    def point(address, name, entity, **fields):
        return dict(key=f"p{address}_{entity}", name=name, address_base=0, address=address, kind="u16",
                    entity=entity, source="simulator", **fields)

    writable = dict(access="RW", minimum=0, maximum=50)
    return json.dumps({
        "schema_version": 1, "identity": {"application": "Test", "firmware": "1", "model": "Ouflex"},
        "points": [
            point(0, "Setpoint", "number", unit="°C", **writable),
            point(3, "Mode", "select", enums={"0": "Off", "1": "Auto"}, **writable),
            point(3, "Pump", "switch", access="RW", minimum=0, maximum=1),
            point(4, "Alarm", "alarm"),
            {**point(2, "Outdoor", "sensor", unit="°C", decimals=1), "kind": "s16"}]})


@contextmanager
def simulated_ouflex():
    """The port of a Modbus TCP simulator in another process."""
    simulator = subprocess.Popen([sys.executable, "-B", str(ROOT / "tools/ouflex_simulator.py"), "--port", "0"],
                                 stdout=subprocess.PIPE, text=True)
    try:
        yield int(simulator.stdout.readline().rsplit(":", 1)[1])
    finally:
        simulator.terminate()
        simulator.wait()


async def check_eh800(root):
    """Set up the YAML platforms of ouman_eh800 from the example configuration."""
    from homeassistant.util.yaml import load_yaml_dict
    from custom_components.ouman_eh800 import ouman

    settings, controller = simulated_eh800(ouman)
    with controller:
        hass = await boot(root, load_yaml_dict(str(root / "configuration.example.yaml")))
        try:
            sensors, numbers = ([s for s in hass.states.async_all(domain) if ".ouman_" in s.entity_id]
                                for domain in ("sensor", "number"))
            assert (len(sensors), len(numbers)) == (28, 15), (sensors, numbers)
            assert sum(s.attributes.get("state_class") == "measurement" for s in sensors) == 27
            for example in (root / "examples").glob("*.yaml"):
                text = await hass.async_add_executor_job(example.read_text)
                for entity in re.findall(r"\b(?:sensor|number)\.ouman_\w+", text):
                    assert hass.states.get(entity), (example.name, entity)
            await hass.services.async_call("number", "set_value", {
                "entity_id": "number.ouman_l1_supply_minimum", "value": 6}, blocking=True)
            assert float(hass.states.get("number.ouman_l1_supply_minimum").state) == 6 and settings[54] == 60
        finally:
            await hass.async_stop(force=True)


async def check_ouflex(root):
    """Add an ouman_ouflex entry, read and write it over Modbus TCP and unload it."""
    from homeassistant.config_entries import ConfigEntryState

    with simulated_ouflex() as port:
        hass = await boot(root, {})
        try:
            values = {"host": "127.0.0.1", "port": port, "unit_id": 1, "auto_ftp_map": False,
                      "allow_writes": True, "map_json": ouflex_document()}

            async def add(*attempts):
                result = await hass.config_entries.flow.async_init("ouman_ouflex", context={"source": "user"})
                for attempt in attempts:
                    assert result["type"] == "form", result
                    result = await hass.config_entries.flow.async_configure(result["flow_id"], attempt)
                    await hass.async_block_till_done()
                return result

            def state(entity):
                return hass.states.get(entity).state

            entry = (await add({**values, "map_json": "{}"}, values))["result"]
            assert entry.state == ConfigEntryState.LOADED, entry.state
            assert (await add(values))["reason"] == "already_configured"
            assert state("sensor.ouman_ouflex_outdoor") == "-12.3"
            assert hass.states.get("sensor.ouman_ouflex_outdoor").attributes["state_class"] == "measurement"
            assert state("binary_sensor.ouman_ouflex_alarm") == "on"
            assert float(state("number.ouman_ouflex_setpoint")) == 7
            for domain, action, data in (("number", "set_value", {"entity_id": "number.ouman_ouflex_setpoint", "value": 9}),
                                         ("select", "select_option", {"entity_id": "select.ouman_ouflex_mode", "option": "Auto"})):
                await hass.services.async_call(domain, action, data, blocking=True)
            await entry.runtime_data.async_refresh()
            await hass.async_block_till_done()
            assert float(state("number.ouman_ouflex_setpoint")) == 9
            assert (state("select.ouman_ouflex_mode"), state("switch.ouman_ouflex_pump")) == ("Auto", "on")
            assert await hass.config_entries.async_unload(entry.entry_id)
        finally:
            await hass.async_stop(force=True)


async def check_controls(root):
    """Settings of the EH-800 and Ouflex profiles: permission, change, replaced entities and map."""
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers import entity_registry as er
    from custom_components.open_hvac import config_flow, diagnostics
    from custom_components.open_hvac.drivers import ouman

    hass = await boot(root, {})
    flow, options = hass.config_entries.flow, hass.config_entries.options

    async def settle(entry):
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.state == ConfigEntryState.LOADED, entry.state

    async def connect(profile, values):
        result = await flow.async_init("open_hvac", context={"source": "user"})
        result = await flow.async_configure(result["flow_id"], {"profile": profile})
        return await flow.async_configure(result["flow_id"], values)

    async def configure(entry, *answers):
        result = await options.async_init(entry.entry_id)
        for answer in answers:
            result = await options.async_configure(result["flow_id"], answer)
        await settle(entry)
        return result

    def states(domain):
        """Name of the point -> state, for the entities of Open HVAC."""
        registry = er.async_get(hass)
        return {entity.original_name: hass.states.get(entity.entity_id).state
                for entity in registry.entities.values() if entity.domain == domain and entity.platform == "open_hvac"}

    async def change(domain, action, name, **data):
        registry = er.async_get(hass)
        target = next(e.entity_id for e in registry.entities.values()
                      if e.domain == domain and e.original_name == name)
        await hass.services.async_call(domain, action, {"entity_id": target, **data}, blocking=True)

    try:
        settings, controller = simulated_eh800(ouman)
        with controller:
            result = await connect("eh800", {"device": "/dev/fake-eh800"})
            assert result["step_id"] == "setpoints", result
            assert next(k for k in result["data_schema"].schema if k == "allow_writes").default() is False
            allow = {"allow_writes": True, "confirmed": True, "setting": "setting_55", "panel_value": 5}
            wrong = await flow.async_configure(result["flow_id"], {**allow, "panel_value": 6})
            assert wrong["errors"]["base"] == "panel_mismatch", wrong
            result = await flow.async_configure(result["flow_id"], {"allow_writes": False})
            entry = result["result"]
            await settle(entry)
            assert len(states("sensor")) == 27 + 15 and not states("number")
            assert float(states("sensor")["L1 Supply maximum"]) == 5
            await configure(entry, allow)
            assert len(states("sensor")) == 27 and len(states("number")) == 15  # None is left unavailable
            await change("number", "set_value", "L1 Supply maximum", value=70)
            assert settings[55] == 700
            await entry.runtime_data.async_refresh()
            assert float(states("number")["L1 Supply maximum"]) == 70
            await configure(entry, {"allow_writes": False})
            assert len(states("sensor")) == 27 + 15 and not states("number")
            assert await hass.config_entries.async_remove(entry.entry_id)

        with simulated_ouflex() as port:
            values = {"host": "127.0.0.1", "port": port, "unit_id": 1}
            document = ouflex_document()
            result = await connect("ouflex", values)
            assert result["errors"]["base"] == "map_not_read", result  # Not a private address
            with patch.object(config_flow, "fetch_application_map", return_value=json.loads(document)):
                result = await flow.async_configure(result["flow_id"], values)
                assert result["step_id"] == "setpoints", result
                result = await flow.async_configure(result["flow_id"], {
                    "allow_writes": True, "confirmed": True, "setting": "p0_number", "panel_value": 7})
                entry = result["result"]
                await settle(entry)
                assert states("number") == {"Setpoint": "7.0"} and states("select") == {"Mode": "Off"}
                assert states("switch") == {"Pump": "off"} and states("sensor") == {"Outdoor": "-12.3"}
                assert states("binary_sensor") == {"Alarm": "on", "Connection": "on"}
                alarm = next(s for s in hass.states.async_all("binary_sensor") if "alarm" in s.entity_id)
                assert alarm.attributes["unacknowledged"] is True and alarm.attributes["priority"] == 1
                await change("number", "set_value", "Setpoint", value=9)
                await change("select", "select_option", "Mode", option="Auto")
                await entry.runtime_data.async_refresh()
                assert states("number") == {"Setpoint": "9.0"} and states("switch") == {"Pump": "on"}
                await change("switch", "turn_off", "Pump")
                await entry.runtime_data.async_refresh()
                assert states("select") == {"Mode": "Off"}
                log = root / ".storage" / f"open_hvac_{entry.entry_id}.jsonl"
                assert (await hass.async_add_executor_job(log.read_text)).count("write_confirmed") == 3
                report = json.dumps(await diagnostics.async_get_config_entry_diagnostics(hass, entry))
                assert not any(private in report for private in ("127.0.0.1", "Setpoint", str(port))), report

                other = json.loads(document)
                other["points"] += [{**other["points"][-1], "key": f"gone{i}", "address": 500 + i} for i in range(5)]
                with patch.object(config_flow, "fetch_application_map", return_value=other):
                    result = await configure(entry, {"next_step_id": "read_map"}, {})
                assert result["errors"]["base"] == "map_mismatch", result  # Description of another application
                options.async_abort(result["flow_id"])
                for pasted, error in ("{}", "map_not_read"), (json.dumps(other), "map_mismatch"):
                    result = await options.async_init(entry.entry_id)
                    result = await options.async_configure(result["flow_id"], {"next_step_id": "paste_map"})
                    result = await options.async_configure(result["flow_id"], {"map_json": pasted})
                    assert result["errors"]["base"] == error, result
                    options.async_abort(result["flow_id"])
                assert states("number") == {"Setpoint": "9.0"} and "map_json" not in entry.options

                result = await configure(entry, {"next_step_id": "points"}, {"selected_points": ["p0_number"]})
                assert result["type"] == "create_entry", result
                assert states("number") == {"Setpoint": "9.0"} and not states("select") and not states("sensor")
                await configure(entry, {"next_step_id": "read_map"}, {})
                assert entry.options["allow_writes"] is False
                assert not states("number") and not states("select") and not states("switch")
                assert states("sensor") == {"Setpoint": "9.0", "Mode": "0.0", "Outdoor": "-12.3"}

                # With no numeric setting, a checkbox alone used to enable changes.
                for key in ("p3_switch", "p3_select"):
                    await configure(entry, {"next_step_id": "points"}, {"selected_points": [key]})
                    result = await configure(entry, {"next_step_id": "controls"})
                    allow = {"allow_writes": True, "confirmed": True, "setting": key}
                    missing = await options.async_configure(result["flow_id"], allow)
                    assert missing["errors"]["base"] == "confirm_panel", missing
                    wrong = await options.async_configure(result["flow_id"], {**allow, "panel_value": 1})
                    assert wrong["errors"]["base"] == "panel_mismatch", wrong
                    assert entry.options["allow_writes"] is False
                    matched = await options.async_configure(result["flow_id"], {**allow, "panel_value": 0})
                    assert matched["type"] == "create_entry", matched
                    await settle(entry)
                    assert entry.options["allow_writes"] is True
                    await configure(entry, {"next_step_id": "controls"}, {"allow_writes": False})
                await configure(entry, {"next_step_id": "read_map"}, {})
        with patch.object(entry.runtime_data.logger, "error") as log:
            await entry.runtime_data.async_refresh()
            await entry.runtime_data.async_refresh()
        log.assert_called_once()  # A lost controller is logged once, not at every poll.
        assert states("binary_sensor") == {"Alarm": "unavailable", "Connection": "off", "Pump": "unavailable"}
        assert await hass.config_entries.async_unload(entry.entry_id)
        print("Open HVAC controls: permission, changes, replaced entities, point map and lost connection passed")
    finally:
        await hass.async_stop(force=True)


async def check_panel(hass, entry, bus, words, port):
    """Use the installed panel commands and an A203 Modbus simulator."""
    from contextlib import AsyncExitStack
    from itertools import count
    import threading

    import aiohttp
    from homeassistant.auth.const import GROUP_ID_ADMIN
    from homeassistant.components import frontend
    from custom_components.open_hvac import coordinator as coordinator_module, ouman, panel

    assert hass.data[frontend.DATA_PANELS][panel.PANEL].require_admin
    url = f"http://127.0.0.1:{port}"
    async with aiohttp.ClientSession() as session, AsyncExitStack() as stack:
        async with session.get(url + panel.SCRIPT) as response:
            assert response.status == 200 and "open-hvac-desk" in await response.text()

        async def connect(admin):
            # Disposable accounts in the temporary Core instance. The first user becomes owner.
            user = await hass.auth.async_create_user(
                "Desk fixture", group_ids=[GROUP_ID_ADMIN] if admin else [], local_only=True)
            assert user.is_admin is admin
            grant = await hass.auth.async_create_refresh_token(user, client_id=url + "/")
            ws = await stack.enter_async_context(session.ws_connect(url + "/api/websocket"))
            assert (await ws.receive_json())["type"] == "auth_required"
            await ws.send_json({"type": "auth", "access_token": hass.auth.async_create_access_token(grant)})
            assert (await ws.receive_json())["type"] == "auth_ok"
            ids = count(1)

            async def send(command, error=None, **data):
                ident = next(ids)
                await ws.send_json({"id": ident, "type": f"open_hvac/{command}", **data})
                response = await asyncio.wait_for(ws.receive_json(), timeout=10)
                assert response["id"] == ident
                if error:
                    assert not response["success"] and response["error"]["code"] == error, response
                    return None
                assert response["success"], response
                return response["result"]

            return send

        send, restricted = await connect(True), await connect(False)
        device = entry.runtime_data.visit.id
        action = dict(device=device, key="l1_room_target", expected=21.4, target=21.5)
        await restricted("desk", "unauthorized")
        await restricted("prepare", "unauthorized", **action)
        await restricted("confirm", "unauthorized", device=device, token="bad")
        old_reads = bus.read.call_count
        snapshot = next(d for d in await send("desk") if d["id"] == device)
        assert snapshot["state"] == "online" and snapshot["access"] == "enabled"
        assert "controller.local" not in json.dumps(snapshot)
        await send("prepare", "review", **{**action, "expected": 21.3})
        await send("prepare", "review", **{**action, "target": 21.45})
        # A confirmation that arrives during a slow poll must still be valid
        # when the lock becomes available.
        coordinator = entry.runtime_data
        waiting = asyncio.Event()
        acquire = coordinator.lock.acquire

        async def queued():
            waiting.set()
            return await acquire()

        preview = await send("prepare", **action)
        async with coordinator.lock:
            with patch.object(coordinator.lock, "acquire", queued):
                task = asyncio.create_task(send("confirm", "expired", device=device, token=preview["token"]))
                await asyncio.wait_for(waiting.wait(), timeout=5)
                coordinator.visit.expire(preview["token"])
        await task
        # A busy executor can also start work after the preview window closes.
        preview = await send("prepare", **action)
        deadline = coordinator.visit.pending.until
        with patch.object(coordinator_module, "time") as clock:
            clock.monotonic.return_value = deadline
            await send("confirm", "expired", device=device, token=preview["token"])
        assert not coordinator.visit.writing and len(coordinator.visit.history) == 1
        preview = await send("prepare", **action)
        assert bus.read.call_count == old_reads and bus.write.call_count == 1
        confirm = dict(device=device, token=preview["token"])
        await send("confirm", "expired", device=device, token="wrong")
        assert await send("confirm", **confirm) == {"confirmed": True}
        await send("confirm", "expired", **confirm)
        assert words[817] == 215 and bus.write.call_count == 2
        assert coordinator.visit.history[-1]["followup"] == "waiting"
        await coordinator.async_refresh()
        assert coordinator.visit.history[-1]["followup"] == "matched"

        preview = await send("prepare", **{**action, "expected": 21.5, "target": 21.6})
        words[817] = 214  # External change on the controller, after preparing.
        confirm["token"] = preview["token"]
        await send("confirm", "unconfirmed", **confirm)
        await send("confirm", "expired", **confirm)
        assert bus.write.call_count == 2 and entry.runtime_data.data["l1_room_target"].value is None
        assert [r["confirmed"] for r in entry.runtime_data.visit.history] == [True, True, False]
        await entry.runtime_data.async_refresh()

        # Losing the caller cannot release a live worker's lock or trigger a retry.
        started, finish = asyncio.Event(), threading.Event()

        def delayed(*args):
            hass.loop.call_soon_threadsafe(started.set)
            assert finish.wait(timeout=5)
            return 21.5

        with patch.object(ouman, "write", side_effect=delayed) as driver:
            task = asyncio.create_task(coordinator.async_write(action["key"], 21.5))
            try:
                await asyncio.wait_for(started.wait(), timeout=5)
                task.cancel()
                await asyncio.sleep(0)
                assert coordinator.lock.locked() and coordinator.visit.writing
                await send("prepare", "review", **action)
            finally:
                finish.set()
            outcome, = await asyncio.gather(task, return_exceptions=True)
            assert isinstance(outcome, asyncio.CancelledError)
            driver.assert_called_once()
            assert coordinator.visit.history[-1]["confirmed"] and not coordinator.visit.writing
        await coordinator.async_refresh()
        assert coordinator.visit.history[-1]["followup"] == "different"
        # A cancelled read still occupies the serial connection until the worker returns.
        started.clear()
        finish.clear()
        preview = await send("prepare", **action)
        with patch.object(coordinator, "_read", side_effect=delayed):
            task = asyncio.create_task(coordinator._async_update_data())
            try:
                await asyncio.wait_for(started.wait(), timeout=5)
                task.cancel()
                await asyncio.sleep(0)
                assert coordinator.lock.locked()
            finally:
                finish.set()
            outcome, = await asyncio.gather(task, return_exceptions=True)
            assert isinstance(outcome, asyncio.CancelledError)
        assert coordinator.visit.state(coordinator) == "stale"
        await coordinator.async_refresh()
        await send("confirm", "expired", device=device, token=preview["token"])
        with patch.object(ouman, "write", return_value=21.4) as driver:
            preview = await send("prepare", **action)
            await send("confirm", "unconfirmed", device=device, token=preview["token"])
            driver.assert_called_once()
            assert not coordinator.visit.history[-1]["confirmed"]
        await coordinator.async_refresh()
    print("Service Desk admin checks, queued expiry, cancellation, readback and follow-up passed")


async def check_usb(hass, start):
    """Native discovery, monitoring, ownership and a moved USB device, with no hardware."""
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers.service_info.usb import UsbServiceInfo
    from homeassistant.helpers.translation import async_get_translations
    from homeassistant.loader import async_get_usb
    from custom_components.open_hvac import ouman, usb_identity
    from custom_components.open_hvac.drivers import ADVANCED, ouman as eh800

    flow = hass.config_entries.flow

    matchers = [m for m in await async_get_usb(hass) if m["domain"] == "open_hvac"]
    assert {(m["vid"], m["pid"]) for m in matchers} == {("EB03", "0920"), ("2764", "1770")}
    labels = await async_get_translations(hass, "fi", "config", ["open_hvac"])
    assert "Lisätäänkö" in labels["component.open_hvac.config.step.usb_confirm.title"]

    async def discover(device, com5=False):
        info = UsbServiceInfo(device=device, vid="2764" if com5 else "EB03", pid="1770" if com5 else "0920",
                              manufacturer="Ouman Oy", description="Ouman 6000" if com5 else "Ouman EH-800",
                              serial_number="shared" if com5 else None)
        return await flow.async_init("open_hvac", context={"source": "usb"}, data=info)

    async def confirm(result, profile):
        result = await flow.async_configure(result["flow_id"], {})
        assert result["type"] == "create_entry", result
        entry = result["result"]
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.state == ConfigEntryState.LOADED, entry.state
        assert entry.data["profile"] == profile and entry.options["allow_writes"] is False
        assert not any(hass.states.async_all(d) for d in ("number", "switch", "select"))
        return entry

    device, moved = "/dev/ttyACM40", "/dev/ttyACM41"
    port = SimpleNamespace(vid=0xEB03, pid=0x0920, device=device)
    devinfo = "Device: OUMAN EH-800B  V3.1.3\r\nSerial Number: 12345678\r\nActuator: motor\r\n"
    with simulated_eh800(eh800)[1], patch.object(usb_identity.list_ports, "comports", return_value=[port]), \
            patch.object(eh800.OumanUSB, "_command", return_value=devinfo) as command, \
            patch.object(eh800.OumanUSB, "property") as change:
        result = await discover(device)
        assert result["step_id"] == "usb_confirm", result
        assert result["description_placeholders"] == {
            "model": "Ouman EH-800B", "firmware": "3.1.3", "device": device, "points": "28", "settings": "15"}
        assert not hass.config_entries.async_entries("open_hvac")
        assert (await discover(device))["reason"] == "already_configured"
        assert (await flow.async_configure(await start("eh800"), {"device": device}))["reason"] == "already_configured"
        assert command.call_count == 1
        command.return_value = devinfo.replace("12345678", "12345679")
        failed = await flow.async_configure(result["flow_id"], {})
        assert failed["errors"] == {"base": "cannot_connect"}
        assert not hass.config_entries.async_entries("open_hvac")
        command.return_value = devinfo
        entry = await confirm(failed, "eh800")
        assert "12345678" not in str(entry.data) and "12345678" not in entry.unique_id
        assert entry.data["firmware"] == "3.1.3" and entry.title == "Ouman EH-800B · USB"
        assert (await discover(device))["reason"] == "already_configured"
        assert (await flow.async_configure(await start("eh800"), {"device": device}))["reason"] == "already_configured"
        port.device = moved
        command.return_value = devinfo.replace("3.1.3", "3.1.4")
        assert (await discover(moved))["reason"] == "already_configured"
        assert entry.data["device"] == device
        command.return_value = devinfo
        assert (await discover(moved))["reason"] == "already_configured"
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.runtime_data.connection["device"] == moved
        assert hass.config_entries.async_entries("open_hvac") == [entry]
        assert all(call.args == ("DEVINFO",) for call in command.call_args_list)
        change.assert_not_called()
        await hass.config_entries.async_remove(entry.entry_id)
        manual = await flow.async_configure(await start("eh800"), {"device": moved})
        manual = await flow.async_configure(manual["flow_id"], {"allow_writes": False})
        await hass.async_block_till_done(wait_background_tasks=True)
        command.reset_mock()
        assert (await discover(moved))["reason"] == "already_configured"
        command.assert_not_called()
        await hass.config_entries.async_remove(manual["result"].entry_id)
        assert (await discover(device))["reason"] == "usb_unavailable"

    with patch.object(ouman.c203_usb, "Session") as session, patch.object(ouman.s203_usb, "Console") as console:
        usb = session.return_value.__enter__.return_value
        replies = {"GETVALUE 1 28": "C203", "GETVALUE 1 12": "3.0.10"}
        console.return_value.cmd.side_effect = replies.__getitem__
        assert (await discover(device, True))["reason"] == "unsupported_usb"
        entries = []
        for path, model, version, profile in ((device, "C203", "1.5.4", "c203_usb"),
                                               (moved, "S203 16M", "3.0.10", "s203_usb")):
            replies.update({"GETVALUE 1 28": model, "GETVALUE 1 12": version})
            usb.struct.side_effect = lambda obj, prop: {
                "value": {28: "C203", 12: "1.5.4"}.get(prop, 1), "flags": 0}
            console.return_value.get.side_effect = lambda obj, prop: {
                "object": obj, "property": prop, "value": "1.000", "flag": 0}
            result = await discover(path, True)
            assert result["description_placeholders"]["settings"] == ("2" if ADVANCED else "0")
            entries.append(await confirm(result, profile))
        assert entries[0].unique_id != entries[1].unique_id
        for entry in entries:
            await hass.config_entries.async_remove(entry.entry_id)
    print("USB confirmation, controller swap, rediscovery, manual entries and shared COM5 serial passed")


async def check(root):
    from homeassistant import config_entries
    from homeassistant.const import __version__
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    config = {}
    if importlib.util.find_spec("hass_frontend"):
        with socket.socket() as test_socket:
            test_socket.bind(("127.0.0.1", 0))
            http_port = test_socket.getsockname()[1]
        config = {"http": {"server_host": ["127.0.0.1"], "server_port": http_port}, "frontend": {}}
    hass = await boot(root, config)
    try:
        flow = hass.config_entries.flow
        covered = set()

        async def start(profile):
            result = await flow.async_init("open_hvac", context={"source": "user"})
            assert result["step_id"] == "user", result
            result = await flow.async_configure(result["flow_id"], {"profile": profile})
            assert result["step_id"] == "connection", result
            return result["flow_id"]

        await check_usb(hass, start)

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

        inputs = {1: 150, 2: 302, 3: 250, 4: 65501, 6: 210, 7: 55, 8: 168, 23: 40, 24: 3, 28: 170}
        holding = {**dict.fromkeys(range(35, 45), 50), 1: 3, 47: 22, 48: 9, 49: 5, 50: 14}

        def airfi_read(address, count, function):
            words = {4: inputs, 3: holding}[function]
            return [words.get(n, 0) for n in range(address, address + count)]

        def airfi_write(address, values, function):
            assert (address, values, function) == (1, [4], 6)
            holding[1] = inputs[24] = values[0]

        from custom_components.open_hvac import config_flow

        with patch.object(ouman, "tcp_client") as client, patch.object(config_flow, "fetch_application_map") as ftp:
            device = client.return_value
            values = {"host": "monitor.invalid", "map_json": ouflex_document()}
            flow_id = await start("ouflex_a")
            bad_map = await flow.async_configure(flow_id, {**values, "map_json": " "})
            assert bad_map["errors"]["base"] == "map_not_read", bad_map
            device.identify.return_value = {"objects": {"0": "Ouman", "1": "Ouflex"}}
            mismatch = await flow.async_configure(flow_id, values)
            assert mismatch["errors"]["base"] == "ouflex_a_identity", mismatch
            device.read.assert_not_called()
            device.identify.return_value = {"objects": {"0": "Ouman", "1": "Ouflex A"}}
            device.read.side_effect = lambda a, n, f: [65501 if a == 2 else 1]
            result = await flow.async_configure(flow_id, values)
            assert result["type"] == "create_entry", result
            entry = result["result"]
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED
            covered.add("ouflex_a")
            assert entry.runtime_data.data["p2_sensor"].value == -3.5
            assert not any(hass.states.async_all(d) for d in ("number", "switch", "select"))
            options = hass.config_entries.options
            menu = await options.async_init(entry.entry_id)
            assert set(menu["menu_options"]) == {"points", "paste_map"}, menu
            await options.async_configure(menu["flow_id"], {"next_step_id": "points"})
            selected = await options.async_configure(menu["flow_id"], {"selected_points": ["p2_sensor"]})
            assert selected["type"] == "create_entry"
            await hass.async_block_till_done()
            assert set(entry.runtime_data.data) == {"p2_sensor"}
            assert await hass.config_entries.async_unload(entry.entry_id)
            device.write.assert_not_called()
            ftp.assert_not_called()

        with patch.object(ouman, "tcp_client") as build_airfi:
            fan = build_airfi.return_value
            fan.read.side_effect = airfi_read
            fan.write.side_effect = airfi_write
            entry = await add("airfi60", {"host": "airfi.invalid"})
            assert entry.runtime_data.data["outdoor"].value == -3.5
            assert not hass.states.async_all("select") and not hass.states.async_all("number")
            options = hass.config_entries.options
            setup = await options.async_init(entry.entry_id)
            confirm = {"allow_writes": True, "confirmed": True, "setting": "fan_level", "panel_value": 3}
            wrong = await options.async_configure(setup["flow_id"], {**confirm, "panel_value": 2})
            assert wrong["errors"]["base"] == "panel_mismatch", wrong
            result = await options.async_configure(setup["flow_id"], confirm)
            assert result["type"] == "create_entry", result
            await hass.async_block_till_done()
            fan.write.assert_not_called()
            selector, = hass.states.async_all("select")
            assert selector.state == "3 - Home" and not hass.states.async_all("number")
            await hass.services.async_call("select", "select_option", {
                "entity_id": selector.entity_id, "option": "4 - Boost"}, blocking=True)
            await entry.runtime_data.async_refresh()
            assert hass.states.get(selector.entity_id).state == "4 - Boost"
            fan.write.assert_called_once_with(1, [4], 6)
            assert await hass.config_entries.async_unload(entry.entry_id)

        with patch.object(ouman.OumanUSB, "measurements", return_value=[(2, "C")] * 28):
            await monitor("eh800", {"device": "/dev/fake-eh800"}, "measurement_1", 2)
        path = ROOT / "tests/fixtures/ouman_eh201v/frames.json"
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
        fixture = await hass.async_add_executor_job(path.with_name("203gt.json").read_text)
        replies = {r["id"]: bytes.fromhex(r["rx"]) for r in json.loads(fixture)["frames"]}
        with patch.object(ouman.SerialClient, "read", replay_eh203):
            entry = await add("lampoassa_203gt", {"device": "/dev/fake-203gt"})
            assert not entry.runtime_data.connection["allow_writes"]
            rows = {e.unique_id.removeprefix(entry.entry_id + "_"): e
                    for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
            assert {e.domain for e in rows.values()} == {"sensor", "binary_sensor"}
            device = dr.async_get(hass).async_get(rows["tank_top"].device_id)
            assert (device.manufacturer, device.model, device.sw_version) == ("Lämpöässä", "203GT", "0.47")
            assert rows["electric_heater_on"].disabled_by == er.RegistryEntryDisabler.INTEGRATION
            assert hass.states.get(rows["compressor_running"].entity_id).state == "on"
            for name, value in (("compressor_hours", 3419), ("heater_hours", 15),
                                ("tank_top", 52), ("tank_bottom", 48.5), ("hot_gas", 95.1)):
                state = hass.states.get(rows[name].entity_id)
                assert float(state.state) == value
                hours = name.endswith("_hours")
                assert state.attributes["state_class"] == ("total_increasing" if hours else "measurement")
                assert state.attributes["unit_of_measurement"] == ("h" if hours else "°C")
            assert await hass.config_entries.async_unload(entry.entry_id)
        with patch.object(ouman.c203_rtu, "Reader") as reader:
            bus = reader.return_value.__enter__.return_value
            bus.read.side_effect = lambda offset, n: [1] if n == 1 else [0, 210]
            await monitor("c203_rtu", {"device": "/dev/fake-rtu"}, "outdoor", 21)
            bus.write.assert_not_called()
            if "c203_rtu" in ouman.SERIAL_SETTINGS:
                # Exercise the actual Advanced setup, including the previous-value proof.
                words = {1000: 210, 752: 200}
                bus.read.side_effect = lambda offset, n: [1] if n == 1 else [0, words.get(offset, 210)]
                bus.write.side_effect = lambda offset, pair: words.update({offset: pair[1]})
                result = await flow.async_configure(await start("c203_rtu"), {"device": "/dev/fake-controls"})
                assert result["step_id"] == "setpoints"
                assert not next(k for k in result["data_schema"].schema if k.schema == "allow_writes").default()
                proof = {"allow_writes": True, "confirmed": True, "setting": "h1_room", "panel_value": 22.0}
                result = await flow.async_configure(result["flow_id"], proof)
                assert result["errors"]["base"] == "panel_mismatch"
                result = await flow.async_configure(result["flow_id"], {**proof, "panel_value": 21.0})
                assert result["type"] == "create_entry", result
                entry = result["result"]
                await hass.async_block_till_done()
                bus.write.assert_not_called()
                assert len(hass.states.async_all("number")) == 2
                await entry.runtime_data.async_write("h1_room", 21.5)
                bus.write.assert_called_once_with(1000, [0, 215])
                assert entry.runtime_data.data["h1_room"].value == 21.5
                assert await hass.config_entries.async_unload(entry.entry_id)
                await hass.config_entries.async_remove(entry.entry_id)
                await hass.async_block_till_done()
                print("Advanced serial setup, panel mismatch and one verified RTU change passed")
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
            from custom_components.open_hvac.drivers import ADVANCED
            option = next(k for k in setup["data_schema"].schema if k.schema == "allow_writes")
            assert option.default() is (not ADVANCED)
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
            if config:
                await check_panel(hass, entry, bus, words, http_port)
            writes = bus.write.call_count
            setup = await options.async_init(entry.entry_id)
            result = await options.async_configure(setup["flow_id"], {"allow_writes": False})
            assert result["type"] == "create_entry", result
            await hass.async_block_till_done()
            assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
            assert entry.options["allow_writes"] is False
            assert not any(p.setting for p in entry.runtime_data.data.values())
            assert not hass.states.async_all("number")  # Replaced by sensors, not left unavailable
            assert any(s.state == "21.4" for s in hass.states.async_all("sensor"))
            from homeassistant.exceptions import HomeAssistantError
            try:
                await entry.runtime_data.async_write("l1_room_target", 22)
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("Write accepted after disabling controls")
            assert bus.write.call_count == writes
            assert await hass.config_entries.async_unload(entry.entry_id)
        assert covered == set(PROFILES), set(PROFILES) - covered
        print(f"Home Assistant {__version__}: all {len(covered)} profiles, UDP, duplicate, options, write and unload passed")
    finally:
        await hass.async_stop(force=True)


def unpack(path, folder):
    """Unpack a trusted release or GitHub source ZIP below its single wrapper directory."""
    with zipfile.ZipFile(path) as archive:
        roots = set()
        for item in archive.infolist():
            if item.is_dir():
                continue
            member = Path(item.filename)
            if member.is_absolute() or ".." in member.parts or len(member.parts) < 2:
                raise ValueError(f"Invalid archive path: {item.filename}")
            roots.add(member.parts[0])
            if len(roots) != 1:
                raise ValueError("Expected one package folder")
            target = folder.joinpath(*member.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))


def install_marketplace(path, folder):
    """Use Core's Marketplace parser and installer on a trusted GitHub source ZIP."""
    from homeassistant.components.marketplace.repositories.base import RepositoryArchive, RepositoryManifest
    from homeassistant.components.marketplace.repositories.integration import _check_loadable_manifest
    from homeassistant.components.marketplace.utils.filters import get_first_directory_in_directory

    archive = RepositoryArchive(Path(path).read_bytes())
    listing = RepositoryManifest.from_dict(json.loads(archive.read("hacs.json")))
    assert listing.name == "Open HVAC" and listing.homeassistant == "2026.11.0"
    domain = get_first_directory_in_directory(archive.tree, "custom_components")
    assert domain == "open_hvac"
    relative = f"custom_components/{domain}"
    target = folder / relative
    archive.extract_directory(relative, str(target))
    _check_loadable_manifest(target, domain)
    print(f"Marketplace: {listing.name} extracted and validated for {domain}")


def main(archives):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if archives[:1] == ["--marketplace"]:
            _, release = archives
            install_marketplace(release, folder)
        else:
            for path in archives:  # Manual packages can share one configuration folder.
                unpack(path, folder)
        if not (folder / "custom_components/open_hvac/manifest.json").is_file():
            raise ValueError("Missing Open HVAC integration")
        sys.path.insert(0, tmp)
        complaints = Complaints()
        logging.getLogger().addHandler(complaints)
        for name, run in (("open_hvac", check), ("open_hvac", check_controls),
                          ("ouman_eh800", check_eh800), ("ouman_ouflex", check_ouflex)):
            if (folder / "custom_components" / name).is_dir():
                asyncio.run(run(folder))
                shutil.rmtree(folder / ".storage")  # The next one starts without these entities.
                print(name, "passed")
        assert not complaints.found, "\n".join(complaints.found)


if __name__ == "__main__":
    main(sys.argv[1:])
