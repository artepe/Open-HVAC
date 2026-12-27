"""On and off settings from the Ouflex point map."""
from homeassistant.components.switch import SwitchEntity

from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "switch", HVACSwitch)


class HVACSwitch(OpenHVACEntity, SwitchEntity):
    @property
    def is_on(self):
        return None if self.value is None else self.value == 1

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_write(self.key, 1)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_write(self.key, 0)
