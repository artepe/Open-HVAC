"""Regression tests for the EH-800B legacy USB adapter (mock transport)."""
import unittest
from unittest.mock import Mock
from custom_components.ouman_eh800.ouman import OumanUSB


class EH800ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.hub = OumanUSB('/dev/serial/by-id/test')
        self.hub._command = Mock()

    def test_full_frame(self):
        self.hub._command.return_value = '\n'.join(f'{i} C' for i in range(28))
        self.assertEqual(len(self.hub.measurements()), 28)

    def test_incomplete_or_overlong_frame(self):
        for count in (0, 27, 29):
            self.hub._command.return_value = '\n'.join(f'{i} C' for i in range(count))
            with self.assertRaises(RuntimeError):
                self.hub.measurements()

    def test_write_ack_matches(self):
        self.hub._command.return_value = "PROPERTY(54):'minimum'(50-950) = 140"
        self.assertEqual(self.hub.property(54, 140)[-1], 140)
        self.hub._command.assert_called_once_with('SET PROPERTY 54 140', 0.18, retries=1)

    def test_uncertain_write_not_retried(self):
        for response in ("", "PROPERTY(55):'other'(50-950) = 140",
                         "PROPERTY(54):'minimum'(50-950) = 150"):
            self.hub._command.reset_mock()
            self.hub._command.return_value = response
            with self.assertRaises(RuntimeError):
                self.hub.property(54, 140)
            self.hub._command.assert_called_once()

    def test_distinct_serial_paths(self):
        self.assertNotEqual(self.hub.device_key, OumanUSB('/dev/serial/by-id/other').device_key)
