"""Service Pro backend for the NIBE F1345 EMMY COM USB view.

The USB session lives in emmy_session.py, a detached process that keeps the
port open until the cable is unplugged. This module starts it when the device
has been on the bus long enough, talks to it over a Unix socket, batches reads,
stores snapshots and keeps the write log.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import emmy_session as es

MIN_AGE = 360
CHUNK = 500
HISTORY = 4320
WRITE_WINDOW = 600
NOT_CONNECTED = -32768

# Registers outside the F1345 table that answered on 8670R2 (2026-12-15).
EXTRA = {
    40969: ("EEPROM stores", ""),
    40965: ("EEPROM failures, total", ""),
    40967: ("EEPROM failures since start", ""),
    43071: ("Display uptime", "s"),
    49228: ("DM start value EP15 (name from the F1355 table)", "DM"),
    49229: ("DM start value EP14 (name from the F1355 table)", "DM"),
}
GROUPS = [
    ("Heating", [(40004, "Outdoor temperature BT1"), (40067, "Outdoor temperature, average"),
                 (40071, "Supply BT25"), (40152, "Return BT71"), (43009, "Calculated supply S1"),
                 (40940, "Degree minutes"), (43086, "Priority"), (44283, "Compressors in heating"),
                 (43084, "Electric addition, power"), (43091, "Electric addition, step"), (45001, "Alarm")]),
    ("Hot water", [(40013, "Hot water top BT7"), (40014, "Hot water charging BT6")]),
    ("Control", [(47206, "Compressor start"), (47540, "Start difference between compressors"),
                 (47007, "Heating curve S1"), (47011, "Curve offset S1"), (47015, "Supply min S1"),
                 (47019, "Supply max S1"), (47375, "Stop heating, outdoor temperature"),
                 (47376, "Stop addition, outdoor temperature"), (47378, "Max difference, compressor"),
                 (47379, "Max difference, addition")]),
    ("Device", [(43001, "Software version"), (43071, "Display uptime"), (40969, "EEPROM stores"),
                (40965, "EEPROM failures, total"), (40967, "EEPROM failures since start")]),
]
# Field, label, EP14 register, EP15 register.
COMPRESSOR = [
    ("state", "State", 43427, 43426), ("prio", "Task", 44243, 44242),
    ("starts", "Starts", 43416, 43414), ("hours", "Operating hours", 43420, 43418),
    ("hw_hours", "Hot water hours", 43424, 43422), ("hot_gas", "Hot gas BT14", 40018, 40087),
    ("condenser_out", "Condenser out BT12", 40017, 40086), ("return", "Return BT3", 40012, 40011),
    ("liquid", "Liquid line BT15", 40019, 40088), ("suction", "Suction gas BT17", 40022, 40089),
    ("evaporation", "Evaporation BP8", 40132, 40131), ("oil", "Oil BT29", 40146, 40145),
    ("brine_in", "Brine in BT10", 40015, 40100), ("brine_out", "Brine out BT11", 40016, 40085),
    ("supply_pump", "Charge pump", 43431, 43430), ("supply_speed", "Charge pump speed", 43437, 43436),
    ("brine_pump", "Brine pump", 43433, 43432), ("brine_speed", "Brine pump speed", 43439, 43438),
    ("start_dm", "DM start value (research)", 49229, 49228),
]
# Snapshot kinds saved before the view was in English.
OLD_KINDS = {"kartta": "map", "laaja": "wide"}


class NotSent(RuntimeError):
    """The session refused the request before any write command."""


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _socket_path(home: Path) -> Path:
    path = home / "session.sock"
    if len(str(path).encode()) < 100:
        return path
    alt = Path("/tmp") / f"openhvac-nibe-{os.getuid()}"
    alt.mkdir(mode=0o700, exist_ok=True)
    st = alt.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RuntimeError(f"Unsafe session folder {alt}")
    return alt / "session.sock"


def _append(path: Path, record: dict) -> None:
    fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    tmp.replace(path)


class Service:
    def __init__(self, root, data):
        self.root = Path(root)
        self.home = Path(data) / "NIBE"
        for d in (self.home, self.home / "snapshots", self.home / "logs"):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.map_path = self.root / "nibe_f1345.json"
        doc = json.loads(self.map_path.read_text(encoding="utf-8"))
        if doc.get("model") != "F1345":
            raise ValueError("Wrong NIBE register file")
        self.source = doc.get("source", "")
        self.regs = {int(k): v for k, v in doc["registers"].items()}
        self.candidates = {int(k): v for k, v in doc.get("candidates", {}).items()}
        missing = [r for _, pts in GROUPS for r, _ in pts if r not in self.regs and r not in EXTRA]
        missing += [r for f in COMPRESSOR for r in f[2:] if r not in self.regs and r not in EXTRA]
        self.overview_ids = sorted({r for _, pts in GROUPS for r, _ in pts} | {r for f in COMPRESSOR for r in f[2:]})
        self.overview_ids = [r for r in self.overview_ids if r not in missing]
        self.sock = _socket_path(self.home)
        self.io = threading.Lock()
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.history: deque = deque(maxlen=HISTORY)
        self.settings_values: dict = {}
        self.write_until = 0.0
        self.cancel = threading.Event()
        self.job: threading.Thread | None = None
        self.state = dict(running=False, kind="", done=0, total=0, error="", result="")

    # ------------------------------------------------------------ session
    def call(self, req: dict, timeout: float = 60.0):
        with self.io:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(timeout)
            try:
                try:
                    s.connect(str(self.sock))
                except (FileNotFoundError, ConnectionRefusedError) as e:
                    raise NotSent("No session is open. Choose Open session.") from e
                s.sendall(json.dumps(req).encode() + b"\n")
                data = b""
                while not data.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            finally:
                s.close()
        if not data:
            raise RuntimeError("The session did not answer")
        res = json.loads(data)
        if not res.get("ok"):
            # A session started by an earlier version does not say whether it sent the write.
            raise (NotSent if res.get("sent") is False else RuntimeError)(res.get("error") or "Session error")
        return res["result"]

    def session(self):
        try:
            return self.call({"op": "status"}, timeout=5)
        except (OSError, RuntimeError, ValueError):
            return None

    def device(self) -> dict:
        if self.proc and self.proc.poll() is not None:
            self.proc = None
        try:
            dev = es.find_device()
            error = ""
        except Exception as e:  # noqa: BLE001
            dev, error = None, str(e)
        st = self.session()
        res = {"present": bool(dev), "error": error, "min_age": MIN_AGE, "session": st,
               "writes_enabled": max(0, round(self.write_until - time.monotonic())), "source": self.source}
        if dev:
            res.update(port=dev.get("port"), serial=dev["serial"], age=dev["age"],
                       wait=max(0, round(MIN_AGE - dev["age"])))
        return res

    def start(self) -> dict:
        if self.session():
            return self.device()
        dev = es.find_device()
        if not dev or not dev.get("port"):
            raise RuntimeError("No NIBE EMMY COM device found. Connect the USB cable.")
        if dev["age"] < MIN_AGE:
            raise RuntimeError(f"The device connected {dev['age']:.0f} s ago. Wait {MIN_AGE - dev['age']:.0f} s more.")
        out = self.home / "logs" / "session-start.log"
        fd = os.open(out, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-I", str(self.root / "emmy_session.py"), "--socket", str(self.sock),
                 "--map", str(self.map_path), "--log-dir", str(self.home / "logs"), "--min-age", str(MIN_AGE)],
                stdin=subprocess.DEVNULL, stdout=fd, stderr=fd, cwd=str(self.home),
                start_new_session=True, close_fds=True)
        finally:
            os.close(fd)
        end = time.monotonic() + 45
        while time.monotonic() < end:
            if self.session():
                return self.device()
            if self.proc.poll() is not None:
                break
            time.sleep(0.25)
        tail = out.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:] or [""]
        try:
            msg = json.loads(tail[0]).get("error") or tail[0]
        except ValueError:
            msg = tail[0]
        raise RuntimeError("The session did not start. " + msg)

    def read(self, ids: list[int], progress=None) -> dict[int, object]:
        """RI for table registers, RL for the rest (ERR -> None)."""
        values: dict[int, object] = {}
        groups = [("RI", [r for r in ids if r in self.regs]), ("RL", [r for r in ids if r not in self.regs])]
        total, done = len(ids), 0
        for verb, regs in groups:
            for i in range(0, len(regs), CHUNK):
                if self.cancel.is_set() and progress:
                    raise RuntimeError("Cancelled")
                chunk = regs[i:i + CHUNK]
                res = self.call({"op": "read", "verb": verb, "regs": chunk})
                values.update({int(k): v for k, v in res["values"].items()})
                done += len(chunk)
                if progress:
                    progress(done, total)
        return values

    # ------------------------------------------------------------ formatting
    def name(self, reg: int) -> str:
        if reg in self.regs:
            return self.regs[reg]["title"]
        if reg in EXTRA:
            return EXTRA[reg][0]
        cands = self.candidates.get(reg)
        return ("? " + cands[0]["title"]) if cands else "?"

    def value(self, reg: int, raw):
        """Scaled value, unit and mapping text."""
        meta = self.regs.get(reg)
        if meta is None:
            unit = EXTRA.get(reg, ("", ""))[1]
            return {"raw": raw, "value": raw, "unit": unit, "text": None if isinstance(raw, int) else raw}
        if raw is None or isinstance(raw, str):
            return {"raw": raw, "value": None, "unit": meta.get("unit", ""), "text": raw}
        if raw == NOT_CONNECTED and meta.get("size") == "s16" and meta.get("factor", 1) == 10:
            return {"raw": raw, "value": None, "unit": meta.get("unit", ""), "text": "not connected"}
        f = meta.get("factor", 1) or 1
        text = (meta.get("mappings") or {}).get(str(raw))
        return {"raw": raw, "value": raw / f if f != 1 else raw, "unit": meta.get("unit", ""),
                "decimals": len(str(f)) - 1, "text": text or None}

    def overview(self) -> dict:
        values = self.read(self.overview_ids)
        t = utc()
        self.history.append({"t": t, "v": values})
        groups = [{"name": g, "rows": [{"reg": r, "label": label, "title": self.name(r), **self.value(r, values.get(r))}
                                       for r, label in pts if r in values]} for g, pts in GROUPS]
        comp = [{"key": k, "label": label,
                 "EP14": {"reg": a, **self.value(a, values.get(a))}, "EP15": {"reg": b, **self.value(b, values.get(b))}}
                for k, label, a, b in COMPRESSOR if a in values and b in values]
        start, diff = values.get(47206), values.get(47540)
        thresholds = ([{"label": "1st compressor", "dm": start}, {"label": "2nd compressor", "dm": start - diff}]
                      if isinstance(start, int) and isinstance(diff, int) else [])
        dm = values.get(40940)
        return {"time": t, "groups": groups, "compressors": comp, "thresholds": thresholds,
                "dm": dm / 10 if isinstance(dm, int) else None}

    def history_rows(self) -> dict:
        keys = [(40940, "DM"), (40071, "BT25"), (43009, "S1 calculated"), (40004, "BT1"),
                (43427, "EP14"), (43426, "EP15"), (43086, "Prio")]
        rows = []
        for h in self.history:
            rows.append([h["t"]] + [self.value(r, h["v"].get(r))["value"] for r, _ in keys])
        return {"columns": ["time"] + [k for _, k in keys], "rows": rows}

    # ------------------------------------------------------------ jobs
    def _run(self, kind: str, fn):
        with self.lock:
            if self.state["running"]:
                raise RuntimeError("Another read is already running")
            self.cancel.clear()
            self.state = dict(running=True, kind=kind, done=0, total=0, error="", result="")

        def progress(done, total):
            with self.lock:
                self.state.update(done=done, total=total)

        def work():
            error, result = "", ""
            try:
                result = fn(progress)
            except Exception as e:  # noqa: BLE001
                error = str(e) or type(e).__name__
            with self.lock:
                self.state.update(running=False, error=error, result=result)

        self.job = threading.Thread(target=work, name="nibe-" + kind, daemon=False)
        self.job.start()
        return dict(self.state)

    def _discovered(self) -> dict:
        path = self.home / "discovery.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def snapshot(self, wide: bool, label: str):
        def fn(progress):
            info = self.call({"op": "ident"})
            ids = sorted(self.regs)
            if wide:
                hidden = [int(k) for k in self._discovered().get("values", {}) if int(k) not in self.regs]
                if not hidden:
                    raise RuntimeError("Find the registers first (Research tab)")
                ids += sorted(set(hidden))
            values = self.read(ids, progress)
            values.update(self.read(list(es.EEPROM)))
            sid = datetime.now().strftime("%Y%m%d-%H%M%S")
            _save(self.home / "snapshots" / f"{sid}.json",
                  {"id": sid, "time": utc(), "label": label[:80], "kind": "wide" if wide else "map",
                   "identity": info["identity"], "clock": info["clock"],
                   "values": {str(k): v for k, v in values.items()}})
            return sid
        return self._run("snapshot", fn)

    def discover(self):
        def fn(progress):
            info = self.call({"op": "ident"})
            ids = list(range(es.FIRST, es.LAST + 1))
            found = {}
            for i in range(0, len(ids), CHUNK):
                if self.cancel.is_set():
                    raise RuntimeError("Cancelled")
                res = self.call({"op": "read", "verb": "RL", "regs": ids[i:i + CHUNK]})
                found.update({k: v for k, v in res["values"].items() if v is not None})
                progress(min(i + CHUNK, len(ids)), len(ids))
            _save(self.home / "discovery.json", {"time": utc(), "identity": info["identity"], "values": found})
            return f"{len(found)} registers"
        return self._run("discover", fn)

    def snapshots(self) -> list[dict]:
        out = []
        for p in sorted((self.home / "snapshots").glob("*.json"), reverse=True)[:200]:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                continue
            kind = d.get("kind", "")
            out.append({"id": d["id"], "time": d["time"], "label": d.get("label", ""), "kind": OLD_KINDS.get(kind, kind),
                        "count": len(d.get("values", {}))})
        return out

    def _snapshot(self, sid) -> dict:
        if not isinstance(sid, str) or not sid.replace("-", "").isdigit():
            raise ValueError("Invalid snapshot")
        path = self.home / "snapshots" / f"{sid}.json"
        if not path.is_file():
            raise ValueError("Snapshot not found")
        return json.loads(path.read_text(encoding="utf-8"))

    def rows(self, values: dict) -> list[dict]:
        return [{"reg": int(k), "title": self.name(int(k)), "hidden": int(k) not in self.regs,
                 "write": bool(self.regs.get(int(k), {}).get("write")), **self.value(int(k), v)}
                for k, v in sorted(values.items(), key=lambda x: int(x[0]))]

    def diff(self, a, b) -> dict:
        A, B = self._snapshot(a), self._snapshot(b)
        va, vb = A["values"], B["values"]
        rows = []
        for k in sorted(set(va) | set(vb), key=int):
            if va.get(k) != vb.get(k):
                r = int(k)
                rows.append({"reg": r, "title": self.name(r), "hidden": r not in self.regs,
                             "a": self.value(r, va.get(k)), "b": self.value(r, vb.get(k))})
        return {"a": {k: A[k] for k in ("id", "time", "label")}, "b": {k: B[k] for k in ("id", "time", "label")},
                "rows": rows}

    def hidden(self) -> dict:
        disc = self._discovered()
        rows = []
        for k, v in sorted(disc.get("values", {}).items(), key=lambda x: int(x[0])):
            r = int(k)
            if r in self.regs:
                continue
            rows.append({"reg": r, "raw": v, "known": EXTRA.get(r, ("", ""))[0],
                         "candidates": [f"{c['model']}: {c['title']}" + (f" (/{c['factor']})" if c["factor"] != 1 else "")
                                        for c in self.candidates.get(r, [])]})
        return {"time": disc.get("time"), "total": len(disc.get("values", {})), "rows": rows}

    # ------------------------------------------------------------ settings and writes
    def settings(self, fresh: bool) -> dict:
        ids = sorted(r for r, m in self.regs.items() if m.get("write"))
        if fresh:
            self.settings_values = {"time": utc(), "values": self.read(ids)}
        vals = self.settings_values.get("values", {})
        rows = []
        for r in ids:
            m = self.regs[r]
            f = m.get("factor", 1) or 1
            rows.append({"reg": r, "title": m["title"], "info": m.get("info", ""), "unit": m.get("unit", ""),
                         "factor": f, "min": m["min"], "max": m["max"], "default": m.get("default"),
                         "mappings": dict(m.get("mappings") or {}),
                         "raw": vals.get(r)})
        return {"time": self.settings_values.get("time"), "rows": rows}

    def allow(self, on: bool) -> dict:
        self.write_until = time.monotonic() + WRITE_WINDOW if on else 0.0
        return {"writes_enabled": max(0, round(self.write_until - time.monotonic()))}

    def write(self, d: dict, undo_of: str = "") -> dict:
        if time.monotonic() > self.write_until:
            raise RuntimeError("Writing is not allowed. Allow writes first (10 min).")
        reg = d.get("reg")
        meta = self.regs.get(reg) if type(reg) is int else None
        if not meta or not meta.get("write"):
            raise ValueError("The register is not writable")
        f = meta.get("factor", 1) or 1
        value = d.get("value")
        if type(value) not in (int, float) or value != value:
            raise ValueError("The value is missing")
        raw = round(value * f)
        if abs(raw - value * f) > 1e-6:
            raise ValueError(f"The resolution is {1 / f:g}")
        if not meta["min"] <= raw <= meta["max"]:
            raise ValueError(f"Allowed range {meta['min'] / f:g}…{meta['max'] / f:g}")
        if type(d.get("expect")) is not int:
            raise ValueError("Read the current setting before writing")
        # Logged before it is sent, and again under the same ID when the result is known. A lost
        # session therefore leaves an entry, and nothing is sent if the log cannot be written.
        path = self.home / "writes.jsonl"
        entry = {"id": datetime.now().strftime("%Y%m%d-%H%M%S-%f-") + str(reg), "time": utc(), "reg": reg,
                 "title": meta["title"], "unit": meta.get("unit", ""), "factor": f, "before": d["expect"],
                 "value": raw, "readback": None, "ok": False, "undo_of": undo_of}
        _append(path, entry)
        try:
            res = self.call({"op": "write", "reg": reg, "value": raw, "expect": d["expect"]})
        except NotSent as e:
            _append(path, {**entry, "refused": str(e)})
            raise
        except (OSError, RuntimeError, ValueError) as e:
            _append(path, {**entry, "error": str(e)})
            self.settings_values.get("values", {}).pop(reg, None)
            raise RuntimeError(f"The write could not be confirmed ({e}). "
                               "Read the settings again before trying again.") from e
        entry.update({k: res[k] for k in ("time", "before", "readback", "ok", "eeprom_before", "eeprom_after",
                                          "error") if k in res})
        _append(path, entry)
        if self.settings_values.get("values") is not None:
            self.settings_values["values"][reg] = entry["readback"]
        return entry

    def writes(self) -> list[dict]:
        path = self.home / "writes.jsonl"
        if not path.is_file():
            return []
        out = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
                out[entry["id"]] = entry  # The settled entry replaces the first one.
            except (KeyError, TypeError, ValueError):  # A line cut short by a crash.
                pass
        return [e for e in reversed(out.values()) if "refused" not in e][:500]

    def undo(self, wid) -> dict:
        entry = next((w for w in self.writes() if w["id"] == wid), None)
        if not entry:
            raise ValueError("Write log entry not found")
        f = entry["factor"]
        # Without a readback, undo only if the register now holds the value that was written.
        left = entry["value"] if entry["readback"] is None else entry["readback"]
        return self.write({"reg": entry["reg"], "value": entry["before"] / f, "expect": left}, undo_of=wid)

    # ------------------------------------------------------------ http
    def handle(self, action: str, d: dict):
        if action == "device":
            return self.device()
        if action == "start":
            return self.start()
        if action == "resync":
            return self.call({"op": "resync"})
        if action == "ident":
            return self.call({"op": "ident"})
        if action == "overview":
            return self.overview()
        if action == "history":
            return self.history_rows()
        if action == "peek":
            reg = d.get("reg")
            if type(reg) is not int or reg not in self.regs:
                raise ValueError("Unknown register")
            raw = self.read([reg])[reg]
            return {"reg": reg, **self.value(reg, raw)}
        if action == "settings":
            return self.settings(bool(d.get("fresh")))
        if action == "allow":
            return self.allow(bool(d.get("on")))
        if action == "write":
            return self.write(d)
        if action == "undo":
            return self.undo(d.get("id"))
        if action == "writes":
            return {"rows": self.writes()}
        if action == "snapshot":
            return self.snapshot(bool(d.get("wide")), str(d.get("label") or ""))
        if action == "discover":
            return self.discover()
        if action == "job":
            with self.lock:
                return dict(self.state)
        if action == "cancel":
            self.cancel.set()
            return {"ok": True}
        if action == "snapshots":
            return {"rows": self.snapshots()}
        if action == "snapshot-rows":
            snap = self._snapshot(d.get("id"))
            return {"id": snap["id"], "time": snap["time"], "label": snap.get("label", ""),
                    "identity": snap.get("identity"), "rows": self.rows(snap["values"])}
        if action == "diff":
            return self.diff(d.get("a"), d.get("b"))
        if action == "hidden":
            return self.hidden()
        raise ValueError("Unknown NIBE action")

    def close(self) -> None:
        """App shutdown: stop a running job. The USB session process keeps running on purpose."""
        self.cancel.set()
        if self.job:
            self.job.join(timeout=30)
