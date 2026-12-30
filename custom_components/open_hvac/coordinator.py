"""One coordinator per connection. Never overlap setpoint writes with polling."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import ouman
from .nibe import Receiver
from .service import Visit
from .profiles import UDP_PORTS, connection

_LOGGER = logging.getLogger(__name__)
SETTINGS_INTERVAL = 300  # Seconds between readings of all EH-800 settings, which take about 15 s.
IO_ERRORS = (OSError, ValueError, RuntimeError, ouman.modbus.ModbusError,
             ouman.c203_rtu.DeviceException)


class ControllerCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        self.push = entry.data["profile"] in UDP_PORTS
        # A previous setup checkbox alone did not verify a panel reading.
        self.connection = {**connection(entry), "journal": hass.config.path(
            ".storage", f"open_hvac_{entry.entry_id}.jsonl")}
        self.visit = Visit()
        self.lock = asyncio.Lock()
        self.settings_due = 0.0
        super().__init__(hass, _LOGGER, name=entry.title, config_entry=entry,
                         update_interval=None if self.push else timedelta(seconds=30),
                         always_update=False)

    async def async_start(self):
        entry = self.config_entry
        if not self.push:
            await self.async_config_entry_first_refresh()
            if entry.data["profile"] == "eh800":
                entry.async_create_background_task(
                    self.hass, self.async_request_refresh(), "Read the EH-800 settings")
            return
        self.data = {}
        receiver = await self.hass.async_add_executor_job(
            Receiver, entry.data, self.async_set_updated_data)
        try:
            transport, _ = await self.hass.loop.create_datagram_endpoint(
                lambda: receiver, local_addr=("0.0.0.0", entry.data["port"]))
        except OSError as err:
            raise ConfigEntryNotReady("Cannot open telemetry port") from err

        @callback
        def expire(now):
            receiver.expire()

        @callback
        def close():
            transport.close()

        entry.async_on_unload(close)
        entry.async_on_unload(async_track_time_interval(self.hass, expire, timedelta(seconds=5)))

    def _read(self):
        points = ouman.poll(self.connection)
        if self.connection["profile"] == "eh800":
            # The settings are too slow for every poll, and the first one must not hold up the
            # start of Home Assistant. Until they are read, their entities are unavailable.
            settings = {key: p for key, p in (self.data or {}).items() if key not in points}
            if self.data is None or time.monotonic() >= self.settings_due:
                settings = {p.key: p for p in ouman.eh800_settings(self.connection, self.data is not None)}
                if self.data is not None:
                    self.settings_due = time.monotonic() + SETTINGS_INTERVAL
            points.update(settings)
        return points

    async def _async_update_data(self):
        if self.push:
            return self.data
        async with self.lock:
            try:
                points = await self.hass.async_add_executor_job(self._read)
                self.visit.last_poll = time.monotonic()
                return points
            except ouman.MapMismatch as err:
                raise UpdateFailed(str(err)) from err
            except IO_ERRORS as err:
                raise UpdateFailed("Controller read failed") from err

    async def async_write(self, key, value, *, expected=None):
        point = self.data.get(key)
        if (not self.last_update_success or not point or point.setting is None or point.value is None
                or (expected is not None and expected != point.value)):
            raise HomeAssistantError("A fresh setpoint reading is required")
        async with self.lock:
            if (not self.visit.enabled(self) or self.config_entry.state is not ConfigEntryState.LOADED
                    or self.config_entry.runtime_data is not self):
                raise HomeAssistantError("Changes have been disabled")
            if self.visit.state(self) != "online" or self.data.get(key) != point:
                raise HomeAssistantError("Setpoint changed, check the panel")
            try:
                confirmed = await self.hass.async_add_executor_job(
                    ouman.write, self.connection, key, value, point.value)
            except IO_ERRORS as err:
                self.visit.record(key, point.value, value, False)
                self.settings_due = 0.0
                self.async_set_updated_data({**self.data, key: replace(point, value=None)})
                raise HomeAssistantError("Change unconfirmed. Check the panel before retrying") from err
            self.visit.record(key, point.value, value, True)
            self.async_set_updated_data({**self.data, key: replace(point, value=confirmed)})
