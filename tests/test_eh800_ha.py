"""EH-800 Home Assistant sensors and settings with minimal stand-ins for Home Assistant classes."""
import asyncio
import importlib
import sys
import types
import unittest
from unittest.mock import Mock, patch


class UpdateFailed(Exception):
    pass


class Coordinator:
    """Keeps an UpdateFailed as Home Assistant does. Any other error is a bug in the integration."""

    def __init__(self, hass, *, logger, name, update_method, update_interval):
        self.update_method, self.data, self.failure = update_method, None, None

    async def async_refresh(self):
        try:
            self.data, self.failure = await self.update_method(), None
        except UpdateFailed as err:
            self.failure = str(err)


class Entity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


class Schema(dict):
    def extend(self, other):
        return Schema(self, **other)


class Number:
    """The parts of NumberEntity that turn _attr_ values into properties."""
    _attr_available = True
    name = property(lambda self: self._attr_name)
    available = property(lambda self: self._attr_available)
    native_value = property(lambda self: self._attr_native_value)
    native_min_value = property(lambda self: self._attr_native_min_value)
    native_max_value = property(lambda self: self._attr_native_max_value)

    def async_write_ha_state(self):
        self.shown = (self.available, self.native_value)


class HomeAssistantError(Exception):
    pass


async def executor(function, *args):
    return function(*args)


HASS = types.SimpleNamespace(async_add_executor_job=executor)


class PlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        modules = {}

        def module(name, **attrs):
            modules[name] = types.ModuleType(name)
            modules[name].__dict__.update(attrs)
        module("voluptuous", Optional=lambda key, default: key)
        module("homeassistant")
        module("homeassistant.components")
        module("homeassistant.components.sensor", PLATFORM_SCHEMA=Schema(), SensorEntity=type("SensorEntity", (), {}))
        module("homeassistant.components.number", PLATFORM_SCHEMA=Schema(), NumberEntity=Number)
        module("homeassistant.exceptions", HomeAssistantError=HomeAssistantError)
        module("homeassistant.helpers")
        module("homeassistant.helpers.config_validation", string=str)
        module("homeassistant.helpers.update_coordinator", CoordinatorEntity=Entity,
               DataUpdateCoordinator=Coordinator, UpdateFailed=UpdateFailed)
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.sensor = importlib.import_module("custom_components.ouman_eh800.sensor")
        cls.number = importlib.import_module("custom_components.ouman_eh800.number")

    def setup_platform(self, measurements):
        added = []
        with patch.object(self.sensor.OumanUSB, "measurements", side_effect=measurements):
            asyncio.run(self.sensor.async_setup_platform(HASS, {"port": "/dev/fake"}, added.extend))
        return added

    def test_values_units_and_statistics(self):
        units = ["C"] * 11 + ["%"] * 16 + ["dig"]
        sensors = self.setup_platform([[(i, unit) for i, unit in enumerate(units, 1)]])
        self.assertEqual([s.native_value for s in sensors], list(range(1, 29)))
        shown = [(s.native_unit_of_measurement, s.device_class, s.state_class) for s in sensors]
        self.assertEqual({shown[0], shown[11], shown[27]},
                         {("°C", "temperature", "measurement"), ("%", None, "measurement"), ("dig", None, None)})
        self.assertEqual(len(set(shown)), 3)

    def test_unplugged_controller_is_an_update_failure(self):
        for error in (OSError("Device not configured"), RuntimeError("Incomplete reply")):
            sensors = self.setup_platform(error)
            self.assertIn(str(error), sensors[0].coordinator.failure)
            self.assertEqual({(s.native_value, s.native_unit_of_measurement, s.state_class) for s in sensors},
                             {(None, None, None)})

    def setting(self, hub):
        added = []
        with patch.object(self.number, "OumanUSB", return_value=hub):
            asyncio.run(self.number.async_setup_platform(
                HASS, {"port": "/dev/fake"}, lambda new, update_before_add: added.extend(new)))
        self.assertEqual(len(added), 15)
        added[0].hass = HASS
        return added[0]

    def test_setting_is_logged_once_while_the_controller_is_away(self):
        hub = Mock()
        number = self.setting(hub)
        with self.assertLogs(self.number._LOGGER, "WARNING") as log:
            hub.get_property.side_effect = OSError("Device not configured")
            number.update()
            number.update()
        self.assertEqual((len(log.output), number.available), (1, False))
        hub.get_property.side_effect = None
        hub.get_property.return_value = (54, "", 50, 950, 200)
        number.update()
        self.assertEqual((number.available, number.native_value), (True, 20))

    def test_setting_change_sends_the_value_that_was_shown(self):
        hub = Mock()
        number = self.setting(hub)
        with self.assertRaisesRegex(HomeAssistantError, "Read the setting"):
            asyncio.run(number.async_set_native_value(25))
        hub.get_property.return_value = (54, "", 50, 950, 200)
        number.update()
        for bad in (4, 96, 20.55):
            with self.assertRaises(HomeAssistantError):
                asyncio.run(number.async_set_native_value(bad))
        hub.property.assert_not_called()
        hub.property.return_value = (54, "", 50, 950, 250)
        asyncio.run(number.async_set_native_value(25))
        hub.property.assert_called_once_with(54, 250, 200)
        self.assertEqual(number.shown, (True, 25))
        hub.property.side_effect = RuntimeError("no reply")
        with self.assertRaisesRegex(HomeAssistantError, "no reply"):
            asyncio.run(number.async_set_native_value(30))
        self.assertEqual(number.shown[0], False)


if __name__ == "__main__":
    unittest.main()
