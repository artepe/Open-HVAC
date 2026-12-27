"""Mango R290 control workspace: the adaptive compressor controller and all 770 pump parameters.

Everything goes through the owner's Home Assistant (REST API, long-lived access token):
  - mango_adaptive entities: mode, rights, targets, restore / analyse buttons
  - number.mango_tuya_local_*_raw: every pump parameter, guarded write
Guards on a parameter write:
  - the parameter must still have the value the user saw; Undo needs the value the change left
  - the value must be inside the entity's own min / max
  - parameters in protection-related groups (EEV, EVI, valve motor, pressure, defrost,
    protection, test tables) need an explicit confirmation word
  - the old value is journaled before the write; the write counts only when HA reports the
    new value with a newer data_received_at (read back from the pump)
  - every change can be undone from the journal
The token is kept in memory, or in the macOS login keychain when the owner asks to remember it.
"""
from __future__ import annotations

import json
import re
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PARAM_PREFIX = "number.mango_tuya_local_"
CONTROL_PREFIXES = ("select.mango_adaptive_", "switch.mango_adaptive_", "number.mango_adaptive_",
                    "button.mango_adaptive_")
READ_PREFIXES = ("sensor.mango_adaptive_",) + CONTROL_PREFIXES
KEY_SENSORS = ("sensor.lampopumppu_paluuvesi", "sensor.lampopumppu_menovesi", "sensor.hp_module_ambient_temperature",
               "sensor.hp_compressor_target_speed", "sensor.hp_running_speed", "sensor.invt_pout_power",
               "sensor.hp_lampoteho_laskettu_3", "sensor.hp_cop_invt_power", "sensor.hp_water_flow_l_min",
               "binary_sensor.hp_defrost_active", "binary_sensor.hp_m0_kompressori_rele", "sensor.hp_fault_summary")
# Tuya parameter groups (parameter_group attribute) that hold protection-related settings
GROUP_NAMES = {0: "User Para", 1: "SYS Para", 2: "Comp Set", 3: "Fan Set", 4: "MORTOR Set", 5: "EEV Set",
               6: "EVI Set", 7: "Defro.Set.", 8: "Anti&FanCoil", 9: "Protect Set.", 10: "Input&Sensor",
               11: "Testing1", 12: "Testing2", 13: "Press Set.", 14: "WorkingFreq", 15: "Protect Set.2",
               16: "SYS Para 2"}
PROTECTED_GROUPS = {4, 5, 6, 7, 9, 11, 12, 13, 15}
# protection-related settings inside otherwise ordinary groups (Comp Set, User Para, ...)
PROTECTED_NAME = re.compile(r"protect|exh|cond.?up|evap.?down|reoil|oil|cur.?lmt|load.?t|blockage|press|"
                            r"defro|anti.?freez|high|low.?p|hp\b|lp\b|eev|evi", re.I)
CONFIRM_WORD = "PROTECTION"
KEYCHAIN_SERVICE = "OpenHVAC Studio Mango HA token"
CONFIRM_SECONDS = 45


class Refused(ValueError):
    """Home Assistant rejected the request, so nothing was changed."""


class MangoControl:
    def __init__(self, data: Path, opener=None, keychain=True):
        self.data = Path(data)
        self.data.mkdir(parents=True, exist_ok=True)
        self.cfg_file = self.data / "mango-control.json"
        self.journal_file = self.data / "mango-writes.jsonl"
        self.lock = threading.Lock()
        self.opener = opener or urllib.request.urlopen
        self.use_keychain = keychain
        cfg = self._cfg()
        self.url = cfg.get("url", "")
        self.token = self._keychain_get(self.url) if (self.url and keychain) else ""

    # ---- small helpers -----------------------------------------------------------------
    def _cfg(self) -> dict:
        try:
            return json.loads(self.cfg_file.read_text())
        except (OSError, ValueError):
            return {}

    def _keychain_get(self, url: str) -> str:
        if not self.use_keychain:
            return ""
        try:
            r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", url, "-w"],
                               capture_output=True, text=True, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def _keychain_set(self, url: str, token: str) -> None:
        if self.use_keychain:
            subprocess.run(["security", "add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", url, "-w", token],
                           capture_output=True, timeout=10, check=True)

    def _req(self, method: str, path: str, body=None, timeout=20):
        if not self.url or not self.token:
            raise ValueError("Connect to Home Assistant first")
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/json"})
        try:
            with self.opener(req, timeout=timeout, context=ssl.create_default_context()) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise Refused("Home Assistant refused the token (401)") from None
            raise (Refused if e.code < 500 else RuntimeError)(f"Home Assistant answered {e.code}") from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"Home Assistant not reachable ({e.reason})") from None
        return json.loads(raw) if raw else None

    def _states(self) -> dict:
        return {s["entity_id"]: s for s in self._req("GET", "/api/states", timeout=30)}

    def _state(self, eid: str) -> dict:
        return self._req("GET", "/api/states/" + eid)

    def _journal(self) -> list:
        """Changes in order. The settled entry replaces the pending one with the same ID."""
        try:
            lines = self.journal_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = {}
        for number, line in enumerate(lines):
            try:
                entry = json.loads(line)
                rows[entry.get("id", number)] = entry
            except (AttributeError, ValueError):  # a line cut short by a crash
                pass
        return list(rows.values())

    def _append(self, entry: dict) -> None:
        with self.journal_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    @staticmethod
    def _param_info(s: dict) -> dict:
        a = s.get("attributes", {})
        g = a.get("parameter_group")
        name = a.get("friendly_name", s["entity_id"]).replace("Mango Tuya Local ", "").replace(" (raw)", "")
        return {"entity": s["entity_id"], "name": name, "group": g, "section": GROUP_NAMES.get(g, str(g)),
                "id": a.get("parameter_id"), "value": s.get("state"), "min": a.get("min"), "max": a.get("max"),
                "step": a.get("step", 1), "description": a.get("description", ""),
                "confidence": a.get("description_confidence", ""),
                "protected": g in PROTECTED_GROUPS or bool(PROTECTED_NAME.search(name)),
                "received": a.get("data_received_at"), "link": a.get("communication_state")}

    # ---- actions -----------------------------------------------------------------------
    def handle(self, action: str, d: dict):
        fn = {"config": self.config, "connect": self.connect, "forget": self.forget, "status": self.status,
              "params": self.params, "control": self.control, "write": self.write, "undo": self.undo,
              "journal": lambda d: {"journal": self._journal()[-200:][::-1]},
              "backup": self.backup}.get(action)
        if fn is None:
            raise ValueError("Unknown Mango action")
        return fn(d or {})

    def config(self, d):
        return {"url": self.url, "connected": bool(self.url and self.token)}

    def connect(self, d):
        url = str(d.get("url", "")).strip().rstrip("/")
        token = str(d.get("token", "")).strip() or (self._keychain_get(url) if url == self.url else "")
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-:\[\]]+(/[A-Za-z0-9._\-/]*)?", url):
            raise ValueError("Enter the Home Assistant address, e.g. http://homeassistant.local:8123")
        if not token:
            raise ValueError("Enter a Home Assistant long-lived access token (Profile > Security)")
        old = (self.url, self.token)
        self.url, self.token = url, token
        try:
            self._req("GET", "/api/")
            states = self._states()
        except Exception:
            self.url, self.token = old
            raise
        self.cfg_file.write_text(json.dumps({"url": url}))
        if d.get("remember"):
            self._keychain_set(url, token)
        n = sum(1 for e in states if e.startswith(PARAM_PREFIX))
        ctrl = "select.mango_adaptive_mode" in states
        return {"message": f"Connected: {n} pump parameters, adaptive controller {'found' if ctrl else 'missing'}",
                "connected": True}

    def forget(self, d):
        if self.use_keychain and self.url:
            subprocess.run(["security", "delete-generic-password", "-s", KEYCHAIN_SERVICE, "-a", self.url],
                           capture_output=True, timeout=10)
        self.token = ""
        return {"message": "Token forgotten", "connected": False}

    def status(self, d):
        st = self._states()
        out = {k: {"state": v["state"], "attributes": v.get("attributes", {})}
               for k, v in st.items() if k.startswith(READ_PREFIXES) or k in KEY_SENSORS}
        return {"time": time.time(), "entities": out}

    def params(self, d):
        st = self._states()
        rows = [self._param_info(s) for k, s in st.items() if k.startswith(PARAM_PREFIX) and k.endswith("_raw")]
        rows.sort(key=lambda r: (r["group"] if isinstance(r["group"], int) else 99, r["id"] or ""))
        return {"params": rows, "confirm_word": CONFIRM_WORD}

    def control(self, d):
        eid = str(d.get("entity", ""))
        if not eid.startswith(CONTROL_PREFIXES):
            raise ValueError("Only Mango adaptive controller entities can be changed here")
        domain = eid.split(".")[0]
        if domain == "select":
            svc, data = "select_option", {"option": str(d.get("option"))}
        elif domain == "switch":
            svc, data = ("turn_on" if d.get("on") else "turn_off"), {}
        elif domain == "number":
            svc, data = "set_value", {"value": float(d.get("value"))}
        else:
            svc, data = "press", {}
        entry = {"id": f"{time.time_ns()}", "t": time.time(), "kind": "control", "entity": eid, "service": svc,
                 "data": data, "result": "pending"}
        self._append(entry)
        try:
            self._req("POST", f"/api/services/{domain}/{svc}", dict(entity_id=eid, **data))
        except Exception as e:  # noqa: BLE001 - journaled and reported
            self._append(dict(entry, result="failed" if isinstance(e, Refused) else "unconfirmed", error=str(e)))
            raise
        self._append(dict(entry, result="sent"))
        return {"message": f"{eid}: {svc} {data or ''}".strip()}

    def write(self, d, *, undo_of=None):
        eid = str(d.get("entity", ""))
        if not (eid.startswith(PARAM_PREFIX) and eid.endswith("_raw")):
            raise ValueError("Not a Mango pump parameter")
        try:
            value = float(d.get("value"))
        except (TypeError, ValueError):
            raise ValueError("Enter a number") from None
        with self.lock:
            s = self._state(eid)
            info = self._param_info(s)
            if info["link"] not in (None, "connected"):
                raise ValueError("The pump's Tuya link is not connected")
            lo, hi = info["min"], info["max"]
            if lo is None or hi is None:
                raise ValueError(f"{info['name']} has no limits in Home Assistant, so it cannot be changed here")
            if not lo <= value <= hi:
                raise ValueError(f"{info['name']}: {value:g} is outside {lo}..{hi}")
            if value != int(value):
                raise ValueError("Pump parameters take whole raw numbers")
            if info["protected"] and d.get("confirm") != CONFIRM_WORD:
                raise ValueError(f"{info['section']} is protection-related: type {CONFIRM_WORD} to confirm")
            try:
                old = float(s["state"])
            except (TypeError, ValueError):
                raise ValueError("Current value unknown: wait for the next parameter report") from None
            if old == value:
                return {"message": f"{info['name']} is already {value:g}", "result": "unchanged"}
            try:
                expected = float(d.get("expected"))
            except (TypeError, ValueError):
                raise ValueError("Update the parameters before changing one") from None
            if old != expected:
                raise ValueError(f"{info['name']} has changed to {old:g} (it was {expected:g}). Nothing was written")
            before = float(s.get("attributes", {}).get("data_received_at") or 0)
            entry = {"id": f"{time.time_ns()}", "t": time.time(), "kind": "write", "entity": eid,
                     "name": info["name"], "section": info["section"], "param_id": info["id"],
                     "old": old, "new": value, "protected": info["protected"], "result": "pending"}
            if undo_of:
                entry["undo_of"] = undo_of
            self._append(entry)
            result, err = "unconfirmed", ""
            try:
                self._req("POST", "/api/services/number/set_value", {"entity_id": eid, "value": value}, timeout=60)
            except Refused as e:
                result, err = "failed", str(e)
            except Exception as e:  # noqa: BLE001 - it may still have reached the pump
                err = str(e)
            deadline = time.time() + CONFIRM_SECONDS
            while result == "unconfirmed" and time.time() < deadline:
                try:
                    cur = self._state(eid)
                    received = float(cur.get("attributes", {}).get("data_received_at") or 0)
                    if float(cur["state"]) == value and received > before:
                        result, err = "verified", ""
                        break
                except (KeyError, TypeError, ValueError):  # unavailable just now
                    pass
                except Exception as e:  # noqa: BLE001 - journaled and reported
                    err = err or str(e)
                time.sleep(1.5)
            entry.update(result=result, error=err, done=time.time())
            self._append(entry)
        msg = {"verified": f"{info['name']}: {old:g} -> {value:g}, read back from the pump",
               "unconfirmed": f"{info['name']}: write sent, the pump did not confirm {value:g} in "
                              f"{CONFIRM_SECONDS} s{f' ({err})' if err else ''}. "
                              "Check the value before trying again.",
               "failed": f"{info['name']}: write failed ({err})"}[result]
        if result != "failed" and not lo <= old <= hi:
            msg += f" The old value is outside {lo}..{hi}, so Undo cannot restore it."
        return {"message": msg, "result": result, "entry": entry}

    def undo(self, d):
        wid = str(d.get("id", ""))
        e = next((e for e in self._journal() if e.get("kind") == "write" and e.get("id") == wid), None)
        if e is None:
            raise ValueError("Change not found in the journal")
        if e.get("result") not in ("verified", "unconfirmed", "pending"):  # pending: Studio stopped in the middle
            raise ValueError("Only applied changes can be undone")
        return self.write({"entity": e["entity"], "value": e["old"], "expected": e["new"],
                           "confirm": d.get("confirm")}, undo_of=wid)

    def backup(self, d):
        rows = self.params({})["params"]
        name = time.strftime("mango-parameters-%Y%m%d-%H%M%S.json")
        path = self.data / name
        path.write_text(json.dumps({"time": time.time(), "source": self.url, "params": rows}, indent=1))
        return {"message": f"{len(rows)} parameters saved to {path}", "path": str(path)}
