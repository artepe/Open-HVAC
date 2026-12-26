"""EH-800 Home Assistant sensors with minimal stand-ins for Home Assistant classes."""
import asyncio
import importlib
import sys
import types
import unittest
from unittest.mock import patch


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


class SensorTests(unittest.TestCase):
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
        module("homeassistant.helpers")
        module("homeassistant.helpers.device_registry", DeviceInfo=dict)
        module("homeassistant.helpers.config_validation", string=str)
        module("homeassistant.helpers.update_coordinator", CoordinatorEntity=Entity,
               DataUpdateCoordinator=Coordinator, UpdateFailed=UpdateFailed)
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.sensor = importlib.import_module("custom_components.ouman_eh800.sensor")

    def setup_platform(self, measurements):
        async def executor(function, *args):
            return function(*args)

        added = []
        with patch.object(self.sensor.OumanUSB, "measurements", side_effect=measurements):
            asyncio.run(self.sensor.async_setup_platform(
                types.SimpleNamespace(async_add_executor_job=executor), {"port": "/dev/fake"}, added.extend))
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


if __name__ == "__main__":
    unittest.main()
