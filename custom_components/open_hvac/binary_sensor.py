"""Digital inputs, alarms, sensor faults and connectivity."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from .entity import CONNECTION, OpenHVACEntity, setup_points
from .profiles import GT_PROFILE, OUFLEX_MODELS, Point


async def async_setup_entry(hass, entry, async_add_entities):
    setup_points(entry, async_add_entities, "binary_sensor", HVACBinary)
    status = None
    if entry.runtime_data.push:
        status = Point("connection", "Telemetry", None, device_class="connectivity")
    elif entry.data["profile"] in (*OUFLEX_MODELS, "airfi60"):
        status = Point(CONNECTION, "Connection", None, device_class="connectivity")
    if status:
        async_add_entities([Connection(entry.runtime_data, status)])


class HVACBinary(OpenHVACEntity, BinarySensorEntity):
    def __init__(self, coordinator, point):
        super().__init__(coordinator, point)
        self._attr_device_class = point.device_class
        if coordinator.config_entry.data["profile"] == "eh203_native" and point.key == "message_hint":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if coordinator.config_entry.data["profile"] == GT_PROFILE and point.key == "electric_heater_on":
            # Active-low is inferred from the relay bit, not verified by a heater start.
            self._attr_entity_registry_enabled_default = False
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
        return self.coordinator.last_update_success and any(
            p.value is not None for p in self.coordinator.data.values())
