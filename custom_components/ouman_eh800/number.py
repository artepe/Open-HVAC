from __future__ import annotations
from datetime import timedelta
import logging
import voluptuous as vol
from homeassistant.components.number import PLATFORM_SCHEMA, NumberEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
import homeassistant.helpers.config_validation as cv
from .const import DEFAULT_PORT, DOMAIN
from .ouman import OumanUSB

_LOGGER = logging.getLogger(__name__)

CONF_PORT = "port"
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({vol.Optional(CONF_PORT, default=DEFAULT_PORT): cv.string})
SCAN_INTERVAL = timedelta(minutes=5)

# property id, label, min raw, max raw, step raw, scale
PROPS = [
    (54, "L1 Supply minimum", 50, 950, 10, 10),
    (55, "L1 Supply maximum", 50, 950, 10, 10),
    (56, "L1 P band", 2, 600, 1, 1),
    (57, "L1 I time", 5, 300, 1, 1),
    (58, "L1 D time", 0, 100, 1, 1),
    (67, "L1 Curve -20C", 0, 1000, 10, 10),
    (69, "L1 Curve -10C", 0, 1000, 10, 10),
    (71, "L1 Curve 0C", 0, 1000, 10, 10),
    (73, "L1 Curve +10C", 0, 1000, 10, 10),
    (75, "L1 Curve +20C", 0, 1000, 10, 10),
    (91, "L1 Summer shutoff", 5, 95, 1, 1),
    (92, "L1 Manual valve position", 0, 100, 1, 1),
    (126, "L1 Max supply change rate", 1, 50, 1, 1),
    (127, "L1 Supply setpoint", 0, 950, 10, 10),
    (134, "L1 Fine adjustment", -40, 40, 1, 10),
]


def _signed(raw: int) -> int:
    return raw - 65536 if raw >= 32768 else raw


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
        self._attr_native_value = _signed(raw) / self.scale

    async def async_set_native_value(self, value):
        value = float(value)
        # Home Assistant validates the range already; this also covers direct calls.
        if not self.native_min_value <= value <= self.native_max_value:
            raise HomeAssistantError(
                f"{self.name}: {value} is outside {self.native_min_value}..{self.native_max_value}"
            )
        raw = int(round(value * self.scale))
        _, _, _, _, returned = await self.hass.async_add_executor_job(
            self.hub.property, self.pid, raw & 0xFFFF
        )
        self._attr_native_value = _signed(returned) / self.scale
        self.async_write_ha_state()
