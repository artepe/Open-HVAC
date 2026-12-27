"""Measurement and status sensors."""
from homeassistant.components.sensor import SensorEntity

from .drivers.pointmap import TOTALS
from .entity import OpenHVACEntity, setup_points


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "sensor", HVACSensor)


class HVACSensor(OpenHVACEntity, SensorEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self._attr_native_unit_of_measurement = point.unit
        self._attr_device_class = point.device_class
        self._attr_state_class = point.state_class
        if point.unit == "°C":
            self._attr_device_class = "temperature"
        if point.unit and point.unit not in TOTALS:
            self._attr_state_class = "measurement"

    @property
    def native_value(self):
        return self.value
