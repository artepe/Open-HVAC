"""Offline history reports use only recorded observations."""

import json
import unittest

from tools.logger import Point, Sample
from tools.logger.report import render


def embedded(html):
    marker = '<script type="application/json" id="history">'
    return json.loads(html.split(marker, 1)[1].split("</script>", 1)[0])


class HistoryReportTests(unittest.TestCase):
    def test_empty_and_offline(self):
        html = render([])
        self.assertEqual(embedded(html), {"source": "", "times": [], "errors": {}, "series": []})
        self.assertIn("default-src 'none'", html)
        self.assertNotRegex(html, r"(?i)\b(?:src|href)\s*=")
        self.assertNotIn("<!--HISTORY-->", html)

    def test_errors_without_any_points(self):
        result = embedded(render([Sample(50, "demo", {}, "Timeout")]))
        self.assertEqual(result["source"], "demo")
        self.assertEqual(result["times"], [50])
        self.assertEqual(result["errors"], {"0": "Timeout"})
        self.assertEqual(result["series"], [])

    def test_dropouts_keep_their_time_and_do_not_affect_statistics(self):
        report = embedded(render([
            Sample(0, "test", {"room": Point(0, "°C", "panel_match")}),
            Sample(1, "test", {"room": Point(None, "°C", "out_of_range")}),
            Sample(3, "test", {}, "Disconnected"),
            Sample(4, "test", {"other": Point(None)}),
            Sample(8, "test", {"room": Point(-5.5, "°C", "derived")}),
        ]))
        self.assertEqual(report["times"], [0, 1, 3, 4, 8])
        self.assertEqual(report["errors"], {"2": "Disconnected"})
        room, other = report["series"]
        self.assertEqual(room["values"], {"0": 0, "4": -5.5})
        self.assertEqual(room["quality"], {"0": "panel_match", "1": "out_of_range", "4": "derived"})
        self.assertEqual(room["stats"], [-5.5, -2.75, 0])
        self.assertEqual(room["count"], 2)
        self.assertEqual(other["count"], 0)
        self.assertIsNone(other["stats"])

    def test_switches_and_different_units(self):
        result = embedded(render([
            Sample(10, "test", {"on": Point(False), "supply": Point(25, "°C")}),
            Sample(20, "test", {"on": Point(True), "supply": Point(77, "°F")}),
        ]))
        switch, celsius, fahrenheit = result["series"]
        self.assertIs(type(switch["values"]["0"]), int)
        self.assertEqual(switch["stats"], [0, 0.5, 1])
        self.assertEqual(celsius["values"], {"0": 25})
        self.assertEqual(fahrenheit["values"], {"1": 77})

    def test_untrusted_fields_stay_in_json_and_round_trip(self):
        raw = '</ScRiPt><script>alert(0)</script><!--HISTORY-->&"\u2028ä'
        html = render([
            Sample(10, raw, {raw: Point(10, raw, raw)}),
            Sample(20, raw, {}, raw),
        ])
        self.assertEqual(html.lower().count("<script"), 2)
        self.assertEqual(html.lower().count("</script>"), 2)
        self.assertNotIn("innerHTML", html)
        report = embedded(html)
        self.assertEqual(report["source"], raw)
        self.assertEqual(report["errors"]["1"], raw)
        item = report["series"][0]
        self.assertEqual(item["name"], raw)
        self.assertEqual(item["unit"], raw)
        self.assertEqual(item["quality"]["0"], raw)

    def test_full_window(self):
        samples = [Sample(i * 500, "demo", {"temp": Point(i, "°C")}) for i in range(10_000)]
        html = render(samples)
        self.assertIn("Simulated data", html)
        item = embedded(html)["series"][0]
        self.assertEqual(item["stats"], [0, 4999.5, 9999])
        self.assertEqual(item["values"]["9999"], 9999)


if __name__ == "__main__":
    unittest.main()
