"""Open HVAC controller integration."""

from homeassistant.helpers import config_validation as cv

DOMAIN = "open_hvac"
PLATFORMS = ["sensor", "binary_sensor", "number", "select", "switch"]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass, config):
    # Headless Core installations keep the same entities without loading a frontend.
    if "frontend" in hass.config.components:
        from .panel import register

        await register(hass)
    return True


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
