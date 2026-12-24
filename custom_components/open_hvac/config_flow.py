"""Pick a controller first so only relevant connection settings are requested."""
from __future__ import annotations

import socket

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
import voluptuous as vol

from . import DOMAIN, ouman
from .profiles import PROFILES, TCP_MODELS, UDP_PORTS, WRITABLE, endpoint


def integer(low, high):
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


def schema(profile):
    fields = {}
    if profile in UDP_PORTS:
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=UDP_PORTS[profile])] = integer(1024, 65535)
        if profile == "f1355":
            fields[vol.Required("assume_f1355", default=False)] = bool
    elif profile in TCP_MODELS or profile in ("ouflex", "ctc"):
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=502)] = integer(1, 65535)
        fields[vol.Required("unit_id", default=1)] = integer(1, 247)
        if profile == "ouflex":
            fields[vol.Required("map_json")] = selector.TextSelector(
                selector.TextSelectorConfig(multiline=True))
        elif profile != "ctc":
            fields[vol.Required("firmware")] = str
    else:
        fields[vol.Required("device")] = str
        if profile == "c203_rtu":
            fields[vol.Required("unit_id", default=10)] = integer(1, 247)
            fields[vol.Required("bridge", default=False)] = bool
    return vol.Schema(fields)


def check_connection(data):
    if data["profile"] in UDP_PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0", data["port"]))
    else:
        ouman.poll(data)


class OpenHVACFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry):
        return config_entry.data["profile"] in WRITABLE

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SetpointOptions()

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            self.profile = user_input["profile"]
            return await self.async_step_connection()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("profile"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[{"value": key, "label": title} for key, title in PROFILES.items()],
                mode=selector.SelectSelectorMode.DROPDOWN)),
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
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_configured()
                try:
                    await self.hass.async_add_executor_job(check_connection, data)
                except (OSError, ValueError, RuntimeError, ouman.modbus.ModbusError,
                        ouman.c203_rtu.DeviceException):
                    errors["base"] = "port_in_use" if self.profile in UDP_PORTS else "cannot_connect"
                else:
                    if self.profile in TCP_MODELS:
                        self.connection_data = data
                        return await self.async_step_setpoints()
                    return self.async_create_entry(title=PROFILES[self.profile], data=data)
            form = self.add_suggested_values_to_schema(form, user_input)
        return self.async_show_form(step_id="connection", data_schema=form, errors=errors,
                                    description_placeholders={"model": PROFILES[self.profile]})


    async def async_step_setpoints(self, user_input=None):
        """Offer known controls by default, but verify the actual panel before enabling."""
        data = self.connection_data
        profile = data["profile"]
        point = ouman.ouman_203.settings(profile, data["firmware"])[0]
        errors = {}
        if user_input is not None:
            enabled = user_input["allow_writes"] is True
            if enabled:
                if user_input.get("confirmed") is not True or "panel_value" not in user_input:
                    errors["base"] = "confirm_panel"
                else:
                    try:
                        readings = await self.hass.async_add_executor_job(
                            ouman.poll, {**data, "allow_writes": True})
                    except (OSError, RuntimeError, ValueError, ouman.modbus.ModbusError):
                        errors["base"] = "identity_failed"
                    else:
                        if readings[point.key].value != user_input["panel_value"]:
                            errors["base"] = "panel_mismatch"
            if not errors:
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=PROFILES[profile], data=data,
                                               options={"allow_writes": enabled})
        form = vol.Schema({
            vol.Required("allow_writes", default=True): bool,
            vol.Optional("confirmed", default=False): bool,
            vol.Optional("panel_value"): vol.Coerce(float),
        })
        if user_input is not None:
            form = self.add_suggested_values_to_schema(form, user_input)
        return self.async_show_form(
            step_id="setpoints", errors=errors, data_schema=form,
            description_placeholders={"model": profile, "firmware": data["firmware"],
                                      "setting": point.name})


class SetpointOptions(config_entries.OptionsFlowWithReload):
    """Compare a panel reading before changing a monitoring entry into controls."""

    async def async_step_init(self, user_input=None):
        data = self.config_entry.data
        profile = data["profile"]
        if profile == "ctc":
            return await self.async_step_heat_pump()
        if profile not in TCP_MODELS:
            return self.async_abort(reason="read_only")
        point = ouman.ouman_203.settings(profile, data["firmware"])[0]
        return await self.compare("init", point.key, user_input, "identity_failed", True, {
            "model": profile, "firmware": data["firmware"], "setting": point.name})

    async def async_step_heat_pump(self, user_input=None):
        """Changes to a heat pump stay off until the user turns them on here."""
        return await self.compare("heat_pump", "hs1_inclination", user_input, "cannot_connect",
                                  False, {"limit": str(ouman.ctc.CHANGES_A_DAY)})

    async def compare(self, step, key, user_input, failure, default, placeholders):
        entry = self.config_entry
        errors = {}
        if user_input is not None:
            if not user_input["allow_writes"]:
                return self.async_create_entry(data={"allow_writes": False})
            if not user_input.get("confirmed") or "panel_value" not in user_input:
                errors["base"] = "confirm_panel"
            elif entry.state != config_entries.ConfigEntryState.LOADED:
                errors["base"] = failure
            else:
                try:
                    async with entry.runtime_data.lock:
                        readings = await self.hass.async_add_executor_job(
                            ouman.poll, {**entry.data, "allow_writes": True})
                except (OSError, RuntimeError, ValueError, ouman.modbus.ModbusError):
                    errors["base"] = failure
                else:
                    if key in readings and readings[key].value == user_input["panel_value"]:
                        return self.async_create_entry(data={"allow_writes": True})
                    errors["base"] = "panel_mismatch"
        form = vol.Schema({
            vol.Required("allow_writes", default=entry.options.get("allow_writes", default)): bool,
            vol.Optional("confirmed", default=False): bool,
            vol.Optional("panel_value"): vol.Coerce(float),
        })
        if user_input is not None:
            form = self.add_suggested_values_to_schema(form, user_input)
        return self.async_show_form(step_id=step, errors=errors, data_schema=form,
                                    description_placeholders=placeholders)
