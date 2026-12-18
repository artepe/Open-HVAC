"""Digital inputs, sensor faults and telemetry connectivity."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from .entity import OpenHVACEntity, setup_points
from .profiles import Point


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "binary_sensor", HVACBinary)
    if entry.runtime_data.push:
        async_add_entities([Connection(entry.runtime_data, Point("connection", "Telemetry", None,
                                                                 device_class="connectivity"))])


class HVACBinary(OpenHVACEntity, BinarySensorEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self._attr_device_class = point.device_class
        if coordinator.config_entry.data["profile"] == "eh203_native" and point.key == "message_hint":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self):
        return self.value


class Connection(HVACBinary):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return any(p.value is not None for p in self.coordinator.data.values())
