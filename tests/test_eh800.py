import unittest
from unittest import mock

from custom_components.ouman_eh800 import ouman


class PropertyTests(unittest.TestCase):
    def setUp(self):
        self.hub = ouman.OumanUSB("/dev/null")
        patcher = mock.patch.object(ouman.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_get_property_parses_reply(self):
        reply = "B:\\>GET PROPERTY 67\r\nPROPERTY(67):'L1_KAYRA_M20'(0-1000) = 650\r\nB:\\>"
        with mock.patch.object(self.hub, "_command", return_value=reply) as command:
            self.assertEqual(self.hub.get_property(67), (67, "L1_KAYRA_M20", 0, 1000, 650))
        command.assert_called_once_with("GET PROPERTY 67", 0.18, retries=1)

    def test_reply_for_other_property_is_retried(self):
        replies = ["PROPERTY(68):'X'(0-10) = 1", "PROPERTY(67):'Y'(0-10) = 2"]
        with mock.patch.object(self.hub, "_command", side_effect=replies):
            self.assertEqual(self.hub.get_property(67)[4], 2)

    def test_set_property_raises_without_valid_reply(self):
        with mock.patch.object(self.hub, "_command", return_value="?"):
            with self.assertRaises(RuntimeError):
                self.hub.property(54, 140)

    def test_late_reply_for_other_property_is_skipped(self):
        reply = (
            "PROPERTY(84):'L1_HUONEKOMPENSOINNIN_I_MAKSIMIRAJA'(1-150) = 60\r\n"
            "PROPERTY(67):'L1_KAYRAN_MENOVESI_5A'(0-1000) = 580\r\n"
        )
        with mock.patch.object(self.hub, "_command", return_value=reply) as command:
            self.assertEqual(self.hub.get_property(67), (67, "L1_KAYRAN_MENOVESI_5A", 0, 1000, 580))
        command.assert_called_once()

    def test_negative_value_comes_back_unsigned(self):
        reply = "PROPERTY(134):'L1_HIENOSAATO_VESI'(65496-40) = 65516\r\n"
        with mock.patch.object(self.hub, "_command", return_value=reply):
            self.assertEqual(self.hub.get_property(134)[4], 65516)

if __name__ == "__main__":
    unittest.main()
