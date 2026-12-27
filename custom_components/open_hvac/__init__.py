"""Open HVAC controller integration."""

DOMAIN = "open_hvac"
PLATFORMS = ["sensor", "binary_sensor", "number", "select", "switch"]


async def async_setup_entry(hass, entry):
    from .coordinator import ControllerCoordinator
    from .entity import remove_replaced

    coordinator = ControllerCoordinator(hass, entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator
    if not coordinator.push:
        remove_replaced(hass, entry, coordinator.data)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
