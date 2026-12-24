"""Shared device identity and per-point availability."""
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .profiles import PROFILES


def platform(point):
    if point.setting:
        return "select" if point.options else "number"
    return "binary_sensor" if point.binary else "sensor"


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
    if coordinator.push and kind != "number":
        entry.async_on_unload(coordinator.async_add_listener(discover))


class OpenHVACEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, point):
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.key = point.key
        self._attr_name = point.name
        self._attr_unique_id = f"{entry.entry_id}_{point.key}"
        firmware = coordinator.data.get("firmware") if entry.data["profile"] == "eh203_native" else None
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "manufacturer": PROFILES[entry.data["profile"]].split()[0],
            "model": entry.title.split(" · ")[0],
            "name": entry.title,
            "sw_version": firmware.value if firmware else entry.data.get("firmware"),
        }

    @property
    def value(self):
        point = self.coordinator.data.get(self.key)
        return None if point is None else point.value

    @property
    def available(self):
        return super().available and self.value is not None
