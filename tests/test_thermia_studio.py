import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import thermia_studio as studio
from thermia_monitor import history, latest, inventory, mqtt_messages


class StudioTests(unittest.TestCase):
    def test_demo_is_offline_and_records_alarm_edge_once(self):
        with tempfile.TemporaryDirectory() as folder, patch("socket.create_connection") as connect:
            path = Path(folder) / "demo.sqlite"
            studio.populate(path)
            data = history(path)
            self.assertEqual(len(data["rpm"]), 60)
            self.assertEqual([e["name"] for e in data["events"]], ["inverter_alarm"])
            rows = latest(path)
            self.assertEqual(next(r["value"] for r in rows if r["name"] == "inverter_alarm"), 0)
            self.assertEqual(len(list(mqtt_messages(rows, "demo"))), 2 * len(rows))
            connect.assert_not_called()

    def test_labels_only_for_indexed_points(self):
        labels = json.loads((TOOLS / "thermia_map_labels.json").read_text())
        for version, count in (("10", 412), ("12", 445), ("14", 455), ("17.1", 484)):
            rows = {f"{r['fc']}/{r['address']}": r for r in inventory(version)}
            self.assertEqual(len(rows), count)
            if version in labels:
                self.assertTrue(labels[version].keys() <= rows.keys())
                self.assertIn("electric meter", rows["4/69"]["name"].lower())
        self.assertNotIn("1/62", labels["14"])
        self.assertNotIn("1/63", labels["14"])

    def test_cli_routes(self):
        for command in ["demo", *studio.COMMANDS]:
            result = subprocess.run([sys.executable, "-B", str(TOOLS / "thermia_studio.py"),
                                     command, "--help"], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"usage:", result.stdout)
