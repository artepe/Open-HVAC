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
            self.assertFalse(any(p.writable for p in points))
