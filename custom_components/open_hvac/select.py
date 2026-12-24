"""Explicitly enabled settings with named choices."""
from homeassistant.components.select import SelectEntity

from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "select", HVACChoice)


class HVACChoice(OpenHVACEntity, SelectEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self._attr_options = list(point.options)

    @property
    def current_option(self):
        return self.value

    async def async_select_option(self, option):
        await self.coordinator.async_write(self.key, option)
