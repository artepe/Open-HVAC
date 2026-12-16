"""Explicitly enabled Modbus temperature setpoints."""
from homeassistant.components.number import NumberEntity, NumberMode

from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "number", HVACSetting)


class HVACSetting(OpenHVACEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_device_class = "temperature"

    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self._attr_native_unit_of_measurement = point.unit
        self._attr_native_min_value = point.setting.minimum
        self._attr_native_max_value = point.setting.maximum
        self._attr_native_step = 10 ** -point.setting.decimals

    @property
    def native_value(self):
        return self.value

    async def async_set_native_value(self, value):
        await self.coordinator.async_write(self.key, value)
