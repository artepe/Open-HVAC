from __future__ import annotations
from datetime import timedelta
import logging
import voluptuous as vol
from homeassistant.components.number import PLATFORM_SCHEMA, NumberEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
import homeassistant.helpers.config_validation as cv
from .const import DEFAULT_PORT, DOMAIN
from .ouman import OumanUSB, PROPS, signed

_LOGGER = logging.getLogger(__name__)

CONF_PORT = "port"
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({vol.Optional(CONF_PORT, default=DEFAULT_PORT): cv.string})
SCAN_INTERVAL = timedelta(minutes=5)


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    hub = OumanUSB(config[CONF_PORT])
    async_add_entities([OumanNumber(hub, *p) for p in PROPS], update_before_add=True)


class OumanNumber(NumberEntity):
    def __init__(self, hub, pid, label, pmin, pmax, step, scale):
        self.hub = hub
        self.pid = pid
        self.scale = scale
        self._attr_name = f"Ouman {label}"
        self._attr_unique_id = f"ouman_eh800_property_{pid}"
        self._attr_native_min_value = pmin / scale
        self._attr_native_max_value = pmax / scale
        self._attr_native_step = step / scale
        self._attr_native_value = None
        if scale == 10:
            self._attr_native_unit_of_measurement = "°C"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "eh800_usb")},
            name="Ouman EH-800B",
            manufacturer="Ouman",
            model="EH-800 / EH-800B",
        )

    def update(self):
        try:
            _, _, _, _, raw = self.hub.get_property(self.pid)
        except (OSError, RuntimeError) as err:
            _LOGGER.warning("Could not read EH-800 property %s: %s", self.pid, err)
            self._attr_available = False
            return
        self._attr_available = True
        self._attr_native_value = signed(raw) / self.scale

    async def async_set_native_value(self, value):
        value = float(value)
        # Home Assistant validates the range already; this also covers direct calls.
        if not self.native_min_value <= value <= self.native_max_value:
            raise HomeAssistantError(
                f"{self.name}: {value} is outside {self.native_min_value}..{self.native_max_value}"
            )
        raw = int(round(value * self.scale))
        if raw / self.scale != value:
            raise HomeAssistantError("Unsupported setting precision")
        if not self.available or self.native_value is None:
            raise HomeAssistantError("Read the setting before changing it")
        expected = round(self.native_value * self.scale)
        try:
            _, _, _, _, returned = await self.hass.async_add_executor_job(
                self.hub.property, self.pid, raw, expected
            )
        except (ValueError, OSError, RuntimeError) as err:
            self._attr_available = False
            self.async_write_ha_state()
            raise HomeAssistantError(str(err)) from err
        self._attr_native_value = signed(returned) / self.scale
        self.async_write_ha_state()
