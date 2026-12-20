import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mango_control_tool as mct  # noqa: E402

mct.CONFIRM_SECONDS = 3


def param(eid, value, group, lo, hi, name):
    return {"entity_id": eid, "state": str(float(value)),
            "attributes": {"min": lo, "max": hi, "step": 1, "parameter_group": group, "parameter_id": "0x0001",
                           "data_received_at": 1000.0, "communication_state": "connected",
                           "description": "test", "friendly_name": f"Mango Tuya Local {name} (raw)"}}


class FakeHA:
    """Just enough of the HA REST API. confirm=False simulates a pump that never reports back."""

    def __init__(self, confirm=True, token="good"):
        self.confirm, self.token, self.calls = confirm, token, []
        self.states = {s["entity_id"]: s for s in [
            param("number.mango_tuya_local_comp_set_proportional_raw", 15, 2, 1, 9000, "Comp Set Proportional"),
            param("number.mango_tuya_local_eev_set_superheat_raw", 50, 5, 0, 100, "EEV Set Superheat"),
            param("number.mango_tuya_local_comp_set_exh_up_limit_raw", 110, 2, 80, 130, "Comp Set Exh Up Limit"),
            {"entity_id": "select.mango_adaptive_mode", "state": "MONITOR ONLY",
             "attributes": {"options": ["OFF", "MONITOR ONLY"]}},
            {"entity_id": "sensor.mango_adaptive_status", "state": "MONITOR", "attributes": {}},
            {"entity_id": "sensor.unrelated", "state": "1", "attributes": {}},
        ]}

    def __call__(self, req, timeout=None, context=None):
        if req.get_header("Authorization") != "Bearer " + self.token:
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
        path = req.full_url.split("://", 1)[1].split("/", 1)[1]
        body = json.loads(req.data) if req.data else None
        self.calls.append((req.get_method(), "/" + path, body))
        if path == "api/":
            out = {"message": "API running."}
        elif path == "api/states":
            out = list(self.states.values())
        elif path.startswith("api/states/"):
            out = self.states[path[len("api/states/"):]]
        elif path == "api/services/number/set_value":
            s = self.states[body["entity_id"]]
            if self.confirm:
                s["state"] = str(float(body["value"]))
                s["attributes"]["data_received_at"] = time.time()
            out = []
        elif path.startswith("api/services/"):
            out = []
        else:
            raise urllib.error.HTTPError(req.full_url, 404, "no", {}, None)
        return io.BytesIO(json.dumps(out).encode())


class MangoControlTests(unittest.TestCase):
    def tool(self, **kw):
        self.ha = FakeHA(**kw)
        t = mct.MangoControl(Path(tempfile.mkdtemp()), opener=self.ha, keychain=False)
        t.connect({"url": "http://ha.test:8123", "token": "good"})
        return t

    def test_connect_rejects_bad_token_and_keeps_state(self):
        t = mct.MangoControl(Path(tempfile.mkdtemp()), opener=FakeHA(), keychain=False)
        with self.assertRaises(ValueError):
            t.connect({"url": "http://ha.test:8123", "token": "bad"})
        self.assertFalse(t.config({})["connected"])

    def test_status_only_mango_entities(self):
        r = self.tool().status({})
        self.assertIn("sensor.mango_adaptive_status", r["entities"])
        self.assertNotIn("sensor.unrelated", r["entities"])

    def test_params_flag_protection(self):
        rows = {p["entity"]: p for p in self.tool().params({})["params"]}
        self.assertFalse(rows["number.mango_tuya_local_comp_set_proportional_raw"]["protected"])
        self.assertTrue(rows["number.mango_tuya_local_eev_set_superheat_raw"]["protected"])
        self.assertTrue(rows["number.mango_tuya_local_comp_set_exh_up_limit_raw"]["protected"])

    def test_write_verified_journaled_and_undone(self):
        t = self.tool()
        r = t.write({"entity": "number.mango_tuya_local_comp_set_proportional_raw", "value": 18})
        self.assertEqual(r["result"], "verified")
        j = t.handle("journal", {})["journal"]
        self.assertEqual((j[0]["old"], j[0]["new"], j[0]["result"]), (15.0, 18.0, "verified"))
        u = t.undo({"id": r["entry"]["id"]})
        self.assertEqual(u["result"], "verified")
        self.assertEqual(self.ha.states["number.mango_tuya_local_comp_set_proportional_raw"]["state"], "15.0")

    def test_limits_and_whole_numbers(self):
        t = self.tool()
        with self.assertRaises(ValueError):
            t.write({"entity": "number.mango_tuya_local_comp_set_exh_up_limit_raw", "value": 140,
                     "confirm": "PROTECTION"})
        with self.assertRaises(ValueError):
            t.write({"entity": "number.mango_tuya_local_comp_set_proportional_raw", "value": 15.5})
        self.assertFalse([c for c in self.ha.calls if c[1].endswith("set_value")])

    def test_protected_needs_confirmation(self):
        t = self.tool()
        with self.assertRaises(ValueError):
            t.write({"entity": "number.mango_tuya_local_eev_set_superheat_raw", "value": 55})
        r = t.write({"entity": "number.mango_tuya_local_eev_set_superheat_raw", "value": 55, "confirm": "PROTECTION"})
        self.assertEqual(r["result"], "verified")

    def test_unconfirmed_write_reported(self):
        t = self.tool(confirm=False)
        r = t.write({"entity": "number.mango_tuya_local_comp_set_proportional_raw", "value": 18})
        self.assertEqual(r["result"], "unconfirmed")

    def test_control_limited_to_adaptive_entities(self):
        t = self.tool()
        with self.assertRaises(ValueError):
            t.control({"entity": "number.mango_tuya_local_comp_set_proportional_raw", "value": 3})
        t.control({"entity": "select.mango_adaptive_mode", "option": "OFF"})
        self.assertEqual(self.ha.calls[-1][1], "/api/services/select/select_option")

    def test_backup_writes_all_parameters(self):
        t = self.tool()
        r = t.backup({})
        data = json.loads(Path(r["path"]).read_text())
        self.assertEqual(len(data["params"]), 3)


if __name__ == "__main__":
    unittest.main()
