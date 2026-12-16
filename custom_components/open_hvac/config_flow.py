"""Pick a controller first so only relevant connection settings are requested."""
from __future__ import annotations

import socket

from homeassistant import config_entries
from homeassistant.helpers import selector
import voluptuous as vol

from . import DOMAIN, ouman
from .profiles import PROFILES, TCP_MODELS, UDP_PORTS, endpoint


def integer(low, high):
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


def schema(profile):
    fields = {}
    if profile in UDP_PORTS:
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=UDP_PORTS[profile])] = integer(1024, 65535)
        if profile == "f1355":
            fields[vol.Required("assume_f1355", default=False)] = bool
    elif profile in TCP_MODELS or profile == "ouflex":
        fields[vol.Required("host")] = str
        fields[vol.Required("port", default=502)] = integer(1, 65535)
        fields[vol.Required("unit_id", default=1)] = integer(1, 247)
        if profile == "ouflex":
            fields[vol.Required("map_json")] = selector.TextSelector(
                selector.TextSelectorConfig(multiline=True))
        else:
            fields[vol.Required("firmware")] = str
            fields[vol.Required("allow_writes", default=False)] = bool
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
                    return self.async_create_entry(title=PROFILES[self.profile], data=data)
            form = self.add_suggested_values_to_schema(form, user_input)
        return self.async_show_form(step_id="connection", data_schema=form, errors=errors,
                                    description_placeholders={"model": PROFILES[self.profile]})
