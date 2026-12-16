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

    def test_bad_ack_never_repeats_a_write(self):
        before = "PROPERTY(54):'Supply'(50-950) = 130"
        for reply in ("", "?", "PROPERTY(55):'Other'(50-950) = 140", OSError("timeout")):
            with self.subTest(reply=reply), mock.patch.object(
                    self.hub, "_command", side_effect=[before, reply]) as command:
                with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                    self.hub.property(54, 140, 130)
                self.assertEqual(command.call_args_list, [
                    mock.call("GET PROPERTY 54", 0.18, retries=1),
                    mock.call("SET PROPERTY 54 140", 0.18, retries=1)])

    def test_check_current_limits_precision_and_noop(self):
        before = "PROPERTY(54):'Supply'(50-150) = 130"
        with mock.patch.object(self.hub, "_command", return_value=before) as command:
            for args in [(54, 140, 120), (54, 140, None), (54, 141, 130),
                         (54, 160, 130), (54, 960, 130), (1, 140, 130)]:
                with self.assertRaises(ValueError):
                    self.hub.property(*args)
            self.assertEqual(self.hub.property(54, 130, 130)[4], 130)
            self.assertTrue(all(c.args[0] == "GET PROPERTY 54" for c in command.call_args_list))

    def test_unknown_controller_limits_never_allow_zero(self):
        with mock.patch.object(self.hub, "_command", return_value="PROPERTY(92):'Valve'(?) = 15") as cmd:
            with self.assertRaises(RuntimeError):
                self.hub.property(92, 0, 15)
            self.assertTrue(all(c.args[0] == "GET PROPERTY 92" for c in cmd.call_args_list))

    def test_set_requires_independent_readback(self):
        before = "PROPERTY(54):'Supply'(50-950) = 130"
        ack = "PROPERTY(54):'Supply'(50-950) = 140"
        with mock.patch.object(self.hub, "_command", side_effect=[before, ack, before]) as cmd:
            with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                self.hub.property(54, 140, 130)
            self.assertEqual(cmd.call_count, 3)
            self.assertEqual(cmd.call_args.args[0], "GET PROPERTY 54")

    def test_negative_adjustment_round_trip(self):
        reply = "PROPERTY(134):'Adjustment'(65496-40) = "
        with mock.patch.object(self.hub, "_command", side_effect=[
                reply + "0", reply + "65516", reply + "65516"]) as cmd:
            self.assertEqual(ouman.signed(self.hub.property(134, -20, 0)[4]), -20)
            self.assertEqual(cmd.call_args_list[1].args[0], "SET PROPERTY 134 65516")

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
