"""Administrator-only Home Assistant sidebar panel and service commands."""
from collections import Counter
from pathlib import Path

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from . import DOMAIN
from .profiles import PROFILES

PANEL = "open-hvac"
SCRIPT = "/open_hvac_static/desk.js"
NUMBER = vol.Any(int, float)


def loaded(hass):
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            yield entry.runtime_data


def find(hass, device):
    entries = list(loaded(hass))
    selected = next((c for c in entries if c.visit.id == device), None)
    if selected and sum(c.config_entry.title == selected.config_entry.title for c in entries) == 1:
        return selected
    return None


@websocket_api.websocket_command({"type": "open_hvac/desk"})
@websocket_api.require_admin
@callback
def desk(hass, connection, msg):
    """A view of the existing coordinators. Opening a panel never polls the equipment."""
    devices = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            coordinator = entry.runtime_data
            devices.append(coordinator.visit.snapshot(coordinator))
        elif not entry.disabled_by and entry.data.get("profile") in PROFILES:
            profile = entry.data["profile"]
            devices.append(dict(id="offline-" + entry.entry_id, model=PROFILES[profile],
                                title=entry.title, profile=profile, state="offline", age=None,
                                access="monitor", points=[], history=[]))
    titles = Counter(d["title"] for d in devices if d["state"] != "offline")
    for d in devices:
        if titles[d["title"]] > 1 and d["access"] == "enabled":
            d["restriction"] = "Give these connections distinct names in Devices & services before editing."
    connection.send_result(msg["id"], devices)


@websocket_api.websocket_command({
    "type": "open_hvac/prepare", vol.Required("device"): str, vol.Required("key"): str,
    vol.Required("expected"): NUMBER, vol.Required("target"): NUMBER,
})
@websocket_api.require_admin
@callback
def prepare(hass, connection, msg):
    coordinator = find(hass, msg["device"])
    try:
        if coordinator is None:
            raise ValueError
        result = coordinator.visit.prepare(coordinator, connection, msg["key"], msg["expected"], msg["target"])
    except ValueError:
        connection.send_error(msg["id"], "review", "Refresh and check the setting on the panel.")
    else:
        hass.loop.call_later(result["seconds"], coordinator.visit.expire, result["token"])
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": "open_hvac/confirm", vol.Required("device"): str, vol.Required("token"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def confirm(hass, connection, msg):
    coordinator = find(hass, msg["device"])
    try:
        if coordinator is None:
            raise ValueError
        async with coordinator.lock:
            # A slow poll may have consumed the entire preview window. Check
            # the loaded entry, token and permissions immediately before I/O.
            if find(hass, msg["device"]) is not coordinator:
                raise ValueError
            change = coordinator.visit.consume(coordinator, connection, msg["token"])
            await coordinator.async_write_locked(coordinator.data[change.key], change.target, until=change.until)
    except ValueError:
        connection.send_error(msg["id"], "expired", "Review the latest reading before making a change.")
    except HomeAssistantError:
        connection.send_error(msg["id"], "unconfirmed", "Check the device panel before any further changes.")
    else:
        connection.send_result(msg["id"], {"confirmed": True})


async def register(hass):
    """Register once for all entries, including installations with several controllers."""
    if frontend.async_panel_exists(hass, PANEL):
        return
    path = Path(__file__).parent / "desk" / "desk.js"
    await hass.http.async_register_static_paths([StaticPathConfig(SCRIPT, str(path), False)])
    for command in (desk, prepare, confirm):
        websocket_api.async_register_command(hass, command)
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL, webcomponent_name="open-hvac-desk",
        sidebar_title="Open HVAC", sidebar_icon="mdi:hvac", module_url=SCRIPT, require_admin=True)
