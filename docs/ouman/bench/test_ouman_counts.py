import unittest
from io import StringIO

from ouman_counts import eh800b, ouflex


class ExportTests(unittest.TestCase):
    def test_duplicate_ids_and_bounds(self):
        data = "[A]//1\nmin_value=-1\nmax_value=3\n[B]//1\nvalue=\n"
        self.assertEqual(eh800b(StringIO(data)), {
            "sections": 2, "distinct_ids": 1, "numeric_bound_pairs": 1})

    def test_invalid_section(self):
        with self.assertRaises(ValueError):
            eh800b(StringIO("[A]//x"))

    def test_repeated_property_and_hidden_fields(self):
        data = "object,property,kind,value\n1,85,error,\n1,85,private,secret\n"
        self.assertEqual(ouflex(StringIO(data)), {
            "objects": 1, "pairs": 1, "rows": 2,
            "outcomes": {"error": 1, "other": 1}})

    def test_incomplete_csv(self):
        with self.assertRaises(ValueError):
            ouflex(StringIO("object,property,kind\n1,85\n"))


if __name__ == "__main__":
    unittest.main()
