"""Shared device identity and per-point availability."""
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .profiles import GT_PROFILE, OUFLEX_MODELS

CONNECTION = "modbus-connection"  # Not a valid key in a point map


def platform(point):
    if point.setting:
        return point.setting.control
    return "binary_sensor" if point.binary else "sensor"


@callback
def remove_replaced(hass, entry, points):
    """Turning changes on or off replaces a sensor with a control or the other way round.

    Home Assistant would keep the old entity as unavailable. It does the same to Ouflex points
    that are no longer in the map or in the selection.
    """
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.removeprefix(entry.entry_id + "_")
        if key in points:
            stale = entity.domain != platform(points[key])
        else:
            stale = entry.data["profile"] in OUFLEX_MODELS and key != CONNECTION
        if stale:
            registry.async_remove(entity.entity_id)


def setup_points(entry, add, kind, cls):
    coordinator = entry.runtime_data
    added = set()

    @callback
    def discover():
        entities = []
        for key, point in coordinator.data.items():
            if key not in added and platform(point) == kind:
                entities.append(cls(coordinator, point))
                added.add(key)
        if entities:
            add(entities)

    discover()
    if coordinator.push and kind in ("sensor", "binary_sensor"):
        entry.async_on_unload(coordinator.async_add_listener(discover))


class OpenHVACEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, point):
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.key = point.key
        self._attr_name = point.name
        self._attr_unique_id = f"{entry.entry_id}_{point.key}"
        firmware = coordinator.connection.get("firmware")
        if entry.data["profile"] in ("eh203_native", GT_PROFILE) and "firmware" in coordinator.data:
            firmware = coordinator.data["firmware"].value
        manufacturer = "NIBE" if coordinator.push else "Ouman"
        if entry.data["profile"] == GT_PROFILE:
            manufacturer = "Lämpöässä"
        if entry.data["profile"] == "airfi60":
            manufacturer = "Airfi"
            firmware = coordinator.data["firmware"].value
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "manufacturer": manufacturer,
            "model": "203GT" if entry.data["profile"] == GT_PROFILE else entry.title.split(" · ")[0],
            "name": entry.title,
            "sw_version": firmware,
        }

    @property
    def value(self):
        point = self.coordinator.data.get(self.key)
        return None if point is None else point.value

    @property
    def available(self):
        return super().available and self.value is not None

    @property
    def extra_state_attributes(self):
        point = self.coordinator.data.get(self.key)
        return None if point is None else point.attributes
