from __future__ import annotations
from datetime import timedelta
import logging
import voluptuous as vol
from homeassistant.components.sensor import PLATFORM_SCHEMA, SensorEntity
from homeassistant.helpers.device_registry import DeviceInfo
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity, DataUpdateCoordinator, UpdateFailed)
from .const import DEFAULT_PORT, DOMAIN
from .eh800_names import NAMES
from .ouman import OumanUSB

CONF_PORT = "port"
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Optional(CONF_PORT, default=DEFAULT_PORT): cv.string,
})
SCAN_INTERVAL = timedelta(seconds=15)
_LOGGER = logging.getLogger(__name__)

async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    hub = OumanUSB(config[CONF_PORT])

    async def _update():
        try:
            return await hass.async_add_executor_job(hub.measurements)
        except (OSError, RuntimeError) as err:
            # Home Assistant logs this once, not on every poll of an unplugged controller.
            raise UpdateFailed(f"EH-800 read failed: {err}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        logger=_LOGGER,
        name="Ouman EH-800 measurements",
        update_method=_update,
        update_interval=SCAN_INTERVAL,
    )
    # YAML platform: there is no config entry, so the config-entry refresh helper cannot be used.
    await coordinator.async_refresh()
    async_add_entities([
        OumanMeasurement(coordinator, i, NAMES.get(i, f"Measurement {i}"))
        for i in range(1, 29)
    ])

class OumanMeasurement(CoordinatorEntity, SensorEntity):
    def __init__(self, coordinator, index, name):
        super().__init__(coordinator)
        self.index = index
        self._attr_name = f"Ouman {name}"
        self._attr_unique_id = f"ouman_eh800_measurement_{index}"

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, "eh800_usb")},
            name="Ouman EH-800B",
            manufacturer="Ouman",
            model="EH-800 / EH-800B",
        )

    @property
    def native_value(self):
        vals = self.coordinator.data or []
        return vals[self.index - 1][0] if len(vals) >= self.index else None

    @property
    def native_unit_of_measurement(self):
        vals = self.coordinator.data or []
        if len(vals) < self.index:
            return None
        unit = vals[self.index - 1][1]
        return "°C" if unit.lower() == "c" else unit

    @property
    def device_class(self):
        return "temperature" if self.native_unit_of_measurement == "°C" else None

    @property
    def state_class(self):
        """Long-term statistics for temperatures and percentages, not for the digital input."""
        return "measurement" if self.native_unit_of_measurement in ("°C", "%") else None
