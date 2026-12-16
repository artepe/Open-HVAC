import unittest

from ouman_203 import PROFILE_MAPS, VERSIONS, eh203_profile


class ProfileTests(unittest.TestCase):
    def test_eh203(self):
        for version in ("1.22", "2.18c"):
            points = eh203_profile(version)
            self.assertEqual(len(points), 18)
            self.assertEqual(points[0].address - 1, 231)
            self.assertEqual(points[0].decimals, 2)
            self.assertFalse(any(p.writable for p in points))
        for version in ("", "1.21", "3.0"):
            with self.assertRaises(ValueError):
                eh203_profile(version)

    def test_modern_profiles(self):
        self.assertEqual(set(VERSIONS), {"A203", "S203", "C203"})
        for model in VERSIONS:
            points = PROFILE_MAPS[model]
            self.assertEqual(len({p.address for p in points}), 8)
            self.assertEqual(sum(p.writable for p in points), 2)


class WriteTests(unittest.TestCase):
    def test_all_settings(self):
        from unittest.mock import Mock
        from ouman_203 import write_setting, settings
        for model, version, offsets in [
                ("EH-201/V", "1.28", [172]), ("EH-201/L", "1.30", [143]),
                ("EH-203", "2.18c", [143, 148, 172]),
                ("A203", "2.0.2", [817, 904]), ("S203", "3.0.10", [792, 712]),
                ("C203", "3.0.10", [584, 750])]:
            points = settings(model, version)
            self.assertEqual(len(points), len(offsets))
            for p, address in zip(points, offsets):
                with self.subTest(model=model, key=p.key):
                    client = Mock()
                    legacy = model.startswith("EH-")
                    client.identify.return_value = {"objects": {
                        "0": "OUMAN", "1": model[3:].replace("/", ""), "2": version.replace(".", "")}}
                    client.read.side_effect = ([[0], [210], [0], [215]] if legacy
                                               else [[210], [215]])
                    self.assertEqual(write_setting(client, model, version, p.key,
                                                   21.5, expected=21), 21.5)
                    client.write.assert_called_once_with(address, [215], function=6 if legacy else 16)
                    client.read.assert_called_with(address, 1, 3)

    def test_modbus200_identity_required_before_change(self):
        from unittest.mock import Mock
        from ouman_203 import write_setting
        for objects in ({}, {"0": "OUMAN", "1": "201V", "2": "144"},
                        {"0": "OUMAN", "1": "201L", "2": "143"},
                        {"0": "Other", "1": "201L", "2": "144"}):
            client = Mock()
            client.identify.return_value = {"objects": objects}
            client.read.side_effect = [[0], [210]]
            with self.assertRaises(ValueError):
                write_setting(client, "EH-201/L", "1.44", "l1_room_target", 22, expected=21)
            client.write.assert_not_called()

    def test_refusals(self):
        from unittest.mock import Mock
        from ouman_203 import write_setting
        client = Mock()
        for key, value in [("outdoor", 20), ("l1_room_target", 60), ("l1_room_target", 20.25)]:
            with self.assertRaises(ValueError):
                write_setting(client, "EH-203", "2.18c", key, value, expected=20)
        client.read.return_value = [255]
        with self.assertRaises(RuntimeError):
            write_setting(client, "EH-203", "2.18c", "l1_room_target", 21, expected=20)
        client.read.return_value = [215]
        with self.assertRaises(ValueError):
            write_setting(client, "A203", "2.0.2", "l1_room_target", 21, expected=20)
        client.write.assert_not_called()
        client.read.return_value = [200]
        with self.assertRaises(RuntimeError):
            write_setting(client, "A203", "2.0.2", "l1_room_target", 21, expected=20)
        client.write.assert_called_once()
