"""Pick a controller first so only relevant connection settings are requested."""
from __future__ import annotations

from contextlib import nullcontext
from ftplib import all_errors as FTP_ERRORS
import json
import socket

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
import voluptuous as vol

from . import DOMAIN, ouman, usb_identity
from .drivers import ADVANCED
from .drivers.ftp_map import fetch_application_map
from .drivers.ouman import MEASUREMENT_COUNT
from .profiles import (CONTROLLABLE, OUFLEX_MODELS, PROFILES, TCP_MODELS, TCP_PROFILES, UDP_PORTS,
                       connection, endpoint, ouflex_map, pasted_map)

READ_ERRORS = (OSError, ValueError, RuntimeError, ouman.modbus.ModbusError, ouman.c203_rtu.DeviceException)
MAP_ERRORS = (ValueError, KeyError, TypeError, *FTP_ERRORS)
MULTILINE = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


def integer(low, high):
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


def choose(choices, **options):
    """A list of key -> name."""
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[{"value": key, "label": name} for key, name in choices.items()],
        mode=selector.SelectSelectorMode.DROPDOWN, **options))


def schema(profile):
    fields = {}
    if profile in UDP_PORTS:
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=UDP_PORTS[profile])] = integer(1024, 65535)
        if profile == "f1355":
            fields[vol.Required("assume_f1355", default=False)] = bool
    elif profile in TCP_PROFILES:
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=502)] = integer(1, 65535)
        fields[vol.Required("unit_id", default=1)] = integer(1, 247)
        if profile == "ouflex":
            fields[vol.Optional("map_json", default="")] = MULTILINE
        elif profile == "ouflex_a":
            fields[vol.Required("map_json")] = MULTILINE
        elif profile in TCP_MODELS:
            fields[vol.Required("firmware")] = str
    else:
        fields[vol.Required("device")] = str
        if profile == "c203_rtu":
            fields[vol.Required("unit_id", default=10)] = integer(1, 247)
            fields[vol.Required("bridge", default=False)] = bool
    return vol.Schema(fields)


def controller_map(host):
    """The point map that an Ouflex controller describes itself, read over FTP."""
    return pasted_map(json.dumps(fetch_application_map(host), ensure_ascii=False))


def check_connection(data):
    if data["profile"] in UDP_PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0", data["port"]))
    else:
        ouman.poll(data)


async def ask_controls(flow, step, data, user_input, *, default, lock=None):
    """Ask whether settings may be changed. Returns the answer as a bool, or a form to show.

    Returns None when the controller has nothing to change. Changes are allowed only when a value read from the controller's own panel matches a fresh
    reading. A wrong model, version, unit ID or point map does not pass that.
    """
    profile, errors = data["profile"], {}
    choices = await flow.hass.async_add_executor_job(ouman.comparable, data)
    if not choices:
        return None
    if user_input is not None:
        if user_input["allow_writes"] is not True:
            return False
        if (user_input.get("confirmed") is not True or "panel_value" not in user_input
                or user_input.get("setting") not in choices):
            errors["base"] = "confirm_panel"
        else:
            try:
                async with lock or nullcontext():
                    value = await flow.hass.async_add_executor_job(
                        ouman.reading, data, user_input["setting"])
            except READ_ERRORS:
                errors["base"] = "identity_failed"
            else:
                if value == user_input["panel_value"]:
                    return True
                errors["base"] = "panel_mismatch"
    fields = {vol.Required("allow_writes", default=default): bool,
              vol.Optional("confirmed", default=False): bool}
    fields[vol.Optional("setting", default=next(iter(choices)))] = choose(choices)
    fields[vol.Optional("panel_value")] = vol.Coerce(float)
    form = vol.Schema(fields)
    if user_input is not None:
        form = flow.add_suggested_values_to_schema(form, user_input)
    model = PROFILES[profile].split(" · ")[0]
    if profile in TCP_MODELS:
        model = f"{model}, version {data['firmware']}"
    return flow.async_show_form(step_id=step, errors=errors, data_schema=form,
                                description_placeholders={"model": model})


class OpenHVACFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry):
        return config_entry.data["profile"] in (*CONTROLLABLE, "ouflex_a")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OuflexOptions() if config_entry.data["profile"] in OUFLEX_MODELS else ControlOptions()

    async def _claim_port(self, device):
        """Reserve the actual tty even when a flow or an entry uses a different ID."""
        configured = [entry.data["device"] for entry in self._async_current_entries(include_ignore=False)
                      if "device" in entry.data]
        port = await self.hass.async_add_executor_job(usb_identity.available_port, device, configured)
        if port is None or self._async_in_progress(include_uninitialized=True, match_context={"serial_port": port}):
            return None
        self.context["serial_port"] = port
        return port

    async def async_step_usb(self, discovery_info):
        """Select a profile by reading the controller, never by USB serial alone."""
        try:
            port = await self._claim_port(discovery_info.device)
            if port is None:
                return self.async_abort(reason="already_configured")
            data = await self.hass.async_add_executor_job(usb_identity.identify, port, discovery_info)
        except usb_identity.UnsupportedUSB:
            return self.async_abort(reason="unsupported_usb")
        except READ_ERRORS:
            return self.async_abort(reason="usb_unavailable")

        self.profile = data["profile"]
        self.connection_data = data
        self.context["title_placeholders"] = {"model": f"Ouman {data['model']}"}
        existing = await self.async_set_unique_id(data.get("usb_id", "serial:" + data["device"]))
        # Only the EH-800 has a verified unit ID. Never carry controls over
        # to a different application, or rebind by a shared COM5 serial.
        updates = None
        if existing and "usb_id" in data and all(
            existing.data.get(k) == data[k] for k in ("profile", "model", "firmware", "usb_id")
        ):
            updates = {"device": port}
        self._abort_if_unique_id_configured(updates=updates)
        return await self.async_step_usb_confirm()

    async def async_step_usb_confirm(self, user_input=None):
        """Recheck the device and measurements before creating a monitoring entry."""
        data = self.connection_data
        errors = {}
        if user_input is not None:
            if await self._claim_port(data["device"]) is None:
                return self.async_abort(reason="already_configured")
            errors = await self._connect(data)
            if not errors:
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"Ouman {data['model']} · USB", data=data,
                                               options={"allow_writes": False})
        return self.async_show_form(
            step_id="usb_confirm", data_schema=vol.Schema({}), errors=errors,
            description_placeholders={
                "model": f"Ouman {data['model']}", "firmware": data["firmware"], "device": data["device"],
                "points": str(MEASUREMENT_COUNT if self.profile == "eh800" else len(ouman.CONSOLE)),
                "settings": str(len(ouman.comparable(data) or {})),
            })

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            self.profile = user_input["profile"]
            return await self.async_step_connection()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("profile"): choose(PROFILES),
        }))

    async def async_step_connection(self, user_input=None):
        errors = {}
        form = schema(self.profile)
        if user_input is not None:
            data = {k: v.strip() if isinstance(v, str) else v for k, v in user_input.items()}
            data["profile"] = self.profile
            try:
                uid = await self.hass.async_add_executor_job(endpoint, data)
            except ValueError:
                errors["base"] = "invalid_config"
            else:
                if "device" in data and await self._claim_port(data["device"]) is None:
                    return self.async_abort(reason="already_configured")
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_configured()
                errors = await self._connect(data)
                if not errors:
                    if self.profile in CONTROLLABLE:
                        self.connection_data = data
                        return await self.async_step_setpoints()
                    return self.async_create_entry(title=PROFILES[self.profile], data=data)
            form = self.add_suggested_values_to_schema(form, user_input)
        return self.async_show_form(step_id="connection", data_schema=form, errors=errors,
                                    description_placeholders={"model": PROFILES[self.profile]})

    async def _connect(self, data):
        if self.profile in OUFLEX_MODELS:
            fetch = self.profile == "ouflex" and not data["map_json"]
            load, source = (controller_map, "host") if fetch else (pasted_map, "map_json")
            try:
                data["map_json"] = await self.hass.async_add_executor_job(load, data[source])
            except MAP_ERRORS:
                return {"base": "map_not_read"}
        try:
            await self.hass.async_add_executor_job(check_connection, data)
        except ouman.OuflexIdentityError:
            return {"base": "ouflex_a_identity"}
        except ouman.MapMismatch:
            return {"base": "map_mismatch"}
        except READ_ERRORS:
            return {"base": "port_in_use" if self.profile in UDP_PORTS else "cannot_connect"}
        return {}

    async def async_step_setpoints(self, user_input=None):
        """Offer known Modbus setpoints by default, but verify the actual panel before enabling."""
        data = self.connection_data
        answer = await ask_controls(self, "setpoints", data, user_input,
                                    default=not ADVANCED and self.profile in TCP_MODELS)
        if isinstance(answer, dict):
            return answer
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=PROFILES[self.profile], data=data,
                                       options={"allow_writes": answer is True})


class ControlOptions(config_entries.OptionsFlowWithReload):
    """Compare a panel reading before changing a monitoring entry into controls."""

    async def async_step_init(self, user_input=None):
        return await self.async_step_controls(user_input)

    async def async_step_controls(self, user_input=None):
        entry = self.config_entry
        if entry.data["profile"] not in CONTROLLABLE:
            return self.async_abort(reason="read_only")
        loaded = entry.state == config_entries.ConfigEntryState.LOADED
        answer = await ask_controls(
            self, "controls", connection(entry), user_input,
            lock=entry.runtime_data.lock if loaded else None,
            default=entry.options.get("allow_writes", not ADVANCED and entry.data["profile"] in TCP_MODELS))
        if answer is None:
            return self.async_abort(reason="nothing_to_change")
        if isinstance(answer, dict):
            return answer
        return self.async_create_entry(data={**entry.options, "allow_writes": answer})


class OuflexOptions(ControlOptions):
    """The point map and the selection can also be changed. A new map turns changes off."""

    async def async_step_init(self, user_input=None):
        if self.config_entry.data["profile"] == "ouflex_a":
            return self.async_show_menu(step_id="init", menu_options=["points", "paste_map"])
        return self.async_show_menu(step_id="init", menu_options=["controls", "points", "read_map", "paste_map"])

    async def _checked_map(self, load, source):
        """Load a map and see that the controller has its registers. Returns (map, errors)."""
        entry = self.config_entry
        loaded = entry.state == config_entries.ConfigEntryState.LOADED
        try:
            text = await self.hass.async_add_executor_job(load, source)
        except MAP_ERRORS:
            return None, {"base": "map_not_read"}
        try:
            async with entry.runtime_data.lock if loaded else nullcontext():
                await self.hass.async_add_executor_job(ouman.poll, {**entry.data, "map_json": text})
        except ouman.OuflexIdentityError:
            return None, {"base": "ouflex_a_identity"}
        except ouman.MapMismatch:
            return None, {"base": "map_mismatch"}
        except READ_ERRORS:
            return None, {"base": "cannot_connect"}
        return text, {}

    async def _map_step(self, step, fields, load, source):
        """Ask first. When the user has answered, there is a source to load the map from."""
        errors = {}
        if source is not None:
            text, errors = await self._checked_map(load, source)
            if not errors:
                # Everything in a new map is shown, and its settings must be verified again.
                return self.async_create_entry(data={"map_json": text, "allow_writes": False})
        return self.async_show_form(step_id=step, errors=errors, data_schema=vol.Schema(fields))

    async def async_step_read_map(self, user_input=None):
        if self.config_entry.data["profile"] != "ouflex":
            return self.async_abort(reason="read_only")
        host = None if user_input is None else self.config_entry.data["host"]
        return await self._map_step("read_map", {}, controller_map, host)

    async def async_step_paste_map(self, user_input=None):
        text = None if user_input is None else user_input["map_json"]
        return await self._map_step("paste_map", {vol.Required("map_json"): MULTILINE}, pasted_map, text)

    async def async_step_points(self, user_input=None):
        entry, errors = self.config_entry, {}
        data = connection(entry)
        _, points = await self.hass.async_add_executor_job(ouflex_map, data["map_json"])
        names = {p.key: f"{p.name} ({p.address})" for p in points}
        if user_input is not None:
            if user_input["selected_points"]:
                return self.async_create_entry(data={**entry.options, **user_input})
            errors["base"] = "no_points"
        return self.async_show_form(step_id="points", errors=errors, data_schema=vol.Schema({
            vol.Required("selected_points", default=data.get("selected_points", list(names))):
                choose(names, multiple=True)}))
