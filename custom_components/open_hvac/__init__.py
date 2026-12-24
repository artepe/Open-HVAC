"""Open HVAC controller integration."""

DOMAIN = "open_hvac"
PLATFORMS = ["sensor", "binary_sensor", "number", "select"]


async def async_setup_entry(hass, entry):
    from .coordinator import ControllerCoordinator

    coordinator = ControllerCoordinator(hass, entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
