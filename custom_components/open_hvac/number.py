"""Explicitly enabled Modbus settings."""
from homeassistant.components.number import NumberEntity, NumberMode

from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "number", HVACSetting)


class HVACSetting(OpenHVACEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        setting = point.setting
        self._attr_device_class = point.device_class or "temperature"
        self._attr_native_unit_of_measurement = point.unit
        self._attr_native_min_value = setting.minimum
        self._attr_native_max_value = setting.maximum
        self._attr_native_step = getattr(setting, "step", None) or 10 ** -setting.decimals

    @property
    def native_value(self):
        return self.value

    async def async_set_native_value(self, value):
        await self.coordinator.async_write(self.key, value)
