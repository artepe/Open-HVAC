"""Settings with a list of named values, from the Ouflex point map."""
from homeassistant.components.select import SelectEntity

from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "select", HVACSelect)


class HVACSelect(OpenHVACEntity, SelectEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self.choices = point.setting.choices
        self._attr_options = list(self.choices.values())

    @property
    def current_option(self):
        return None if self.value is None else self.choices.get(str(int(self.value)))

    async def async_select_option(self, option):
        # The map does not allow two values with the same name.
        raw = next(raw for raw, name in self.choices.items() if name == option)
        await self.coordinator.async_write(self.key, int(raw))
