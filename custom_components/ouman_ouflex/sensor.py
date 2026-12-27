from homeassistant.components.sensor import SensorEntity
from .entity import OuflexEntity, setup_platform
from .pointmap import TOTALS


async def async_setup_entry(hass, entry, async_add_entities):
    await setup_platform(entry, async_add_entities, 'sensor', OuflexSensor)


class OuflexSensor(OuflexEntity, SensorEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        if point.unit == '°C':
            self._attr_device_class = 'temperature'
        if point.unit and point.unit not in TOTALS:
            self._attr_state_class = 'measurement'

    @property
    def native_value(self):
        return self.value

    @property
    def native_unit_of_measurement(self):
        return self.point.unit
