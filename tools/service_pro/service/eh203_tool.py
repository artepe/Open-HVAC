"""Ouman EH-203 over RS-232 for Service Pro Studio.

Studio runs the OpenHVAC EH-203 panel (bundled in Service/eh203) as a child process on a
free loopback port, and the EH-203 page talks to it through /api/eh203/*. The panel does all
serial work: one reader per port, guarded setting writes (read twice, write the block once,
read back twice) and the write journal with undo. Nothing here talks to the controller.
"""
from __future__ import annotations

import atexit
import http.client
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent / "eh203"
PORT_PATTERN = re.compile(r"^(/dev/(cu|tty)\.[A-Za-z0-9._-]+|COM\d+)$")
# The panel exits on its own when nobody asks for its state for this long (Studio crashed).
IDLE = 90


class EH203:
    def __init__(self, data: Path, root: Path = ROOT, python: str = sys.executable):
        self.data = Path(data)
        self.root = Path(root)
        self.python = python
        self.lock = threading.Lock()
        self.proc = None
        self.http = None
        self.serial = self.session = None
        atexit.register(self.stop_child)

    # ---- child process -----------------------------------------------------------
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop_child(self):
        proc, self.proc, self.http = self.proc, None, None
        self.serial = self.session = None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def start_child(self, serial, writes):
        if not (self.root / "tools" / "eh203_panel" / "__main__.py").exists():
            raise ValueError("The EH-203 panel is missing from this Studio build")
        args = [self.python, "-B", "-u", "-m", "tools.eh203_panel", "--http", "0", "--idle", str(IDLE)]
        if serial is None:
            # The panel builds its synthetic blocks in memory. No port and no live journal.
            args.append("--demo")
        else:
            args.extend(["--port", serial, "--journal", str(self.data / "eh203-writes.jsonl"),
                         "--allow-writes" if writes else "--read-only"])
        proc = subprocess.Popen(args, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env={"PYTHONDONTWRITEBYTECODE": "1",
                                                                          "PATH": "/usr/bin:/bin"})
        deadline = time.monotonic() + 15
        line = ""
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line and proc.poll() is not None:
                break
            match = re.match(r"http://127\.0\.0\.1:(\d+)/", line.strip())
            if match:
                self.proc, self.http, self.serial = proc, int(match.group(1)), serial
                self.session = secrets.token_urlsafe(16)
                log = (self.data / "eh203-panel.log").open("a", encoding="utf-8") if serial else None
                threading.Thread(target=self._drain, args=(proc, log), daemon=True).start()
                return
        proc.kill()
        proc.wait()
        raise ValueError("The EH-203 panel did not start: " + (line.strip() or "no output"))

    @staticmethod
    def _drain(proc, log):
        with proc.stdout:
            if log is None:
                for _ in proc.stdout:
                    pass
                return
            with log:
                for line in proc.stdout:
                    log.write(line)
                    log.flush()

    def call(self, path, body=None, timeout=60):
        if not self.running():
            raise ValueError("EH-203 connection is not running")
        conn = http.client.HTTPConnection("127.0.0.1", self.http, timeout=timeout)
        host = f"127.0.0.1:{self.http}"
        headers = {"Host": host, "Origin": "http://" + host, "X-Panel": "refresh"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        try:
            method = "GET" if body is None and path in ("state", "archive") else "POST"
            conn.request(method, "/api/" + path, data, headers)
            response = conn.getresponse()
            payload = response.read()
        finally:
            conn.close()
        try:
            result = json.loads(payload or b"{}")
        except json.JSONDecodeError:
            result = {}
        if response.status != 200:
            raise ValueError(result.get("error") or f"EH-203 panel answered {response.status}")
        return result

    # ---- Studio API ----------------------------------------------------------------
    def handle(self, action, d):
        fn = getattr(self, "do_" + action.replace("-", "_"), None)
        if fn is None:
            raise ValueError("Unknown EH-203 action")
        # Multiple Studio windows share one reader. A confirmation from a closed
        # simulator (or a previous device) must never reach its replacement.
        d = d or {}
        with self.lock:
            if action not in ("open", "state", "ports") and self.running() and d.get("session") != self.session:
                raise ValueError("EH-203 session changed. Read the controller first")
            return fn(d)

    def do_ports(self, d):
        from serial.tools.list_ports import comports
        ports = []
        for p in comports():
            if p.device.startswith("/dev/cu.") and ("Bluetooth" in p.device or "debug" in p.device):
                continue
            ports.append(dict(device=p.device, description=p.description or "", vid=p.vid, pid=p.pid))
        return dict(ports=ports, running=self.running(), serial=self.serial if self.running() else None)

    def do_open(self, d):
        if not self.running():
            self.start_child(None, False)
        return self.do_state(d)

    def do_reset(self, d):
        if not self.running() or self.serial is not None:
            raise ValueError("Only a running simulation can be reset")
        self.stop_child()
        return self.do_open(d)

    def do_start(self, d):
        serial = str(d.get("port", "")).strip()
        if not PORT_PATTERN.fullmatch(serial):
            raise ValueError("Select the serial port of the EH-203 adapter")
        if self.running():
            if self.serial is not None:
                raise ValueError("Disconnect the active controller first")
            self.stop_child()
        self.start_child(serial, d.get("writes") is True)
        self.call("refresh", {})
        return self.do_state(d)

    def do_stop(self, d):
        self.stop_child()
        return dict(running=False)

    def do_state(self, d):
        if not self.running():
            return dict(running=False)
        state = self.call("state")
        if state["demo"] != (self.serial is None):
            raise ValueError("Unexpected EH-203 source")
        if state["demo"]:
            archive = self.call("archive")
            state.update(view=archive["view"], history=archive["history"])
        points = (state.get("view") or {}).get("points", {})
        water_lock = any(points.get(k, {}).get("value") is None for k in ("dhw_supply", "dhw_target"))
        return dict(state, running=True, serial=self.serial, session=self.session, water_lock=water_lock)

    def _change(self, d, *, undo=False):
        if not self.running():
            raise ValueError("EH-203 connection is not running")
        state = self.do_state(d)
        if (d.get("confirm") is not True or d.get("generation") != state["generation"]
                or d.get("revision") != state["revision"] or not state["view"] or not state["writes"]["enabled"]):
            raise ValueError("Read the controller first")
        if undo:
            entry = next((e for e in state["writes"]["journal"] if e["n"] == d.get("n")), None)
            if not entry or entry["generation"] != state["generation"]:
                raise ValueError("Unknown change")
            key = entry["key"]
        else:
            key = str(d["key"])
        if key.startswith("dhw_") and state["water_lock"]:
            raise ValueError("Hot water locked")
        if undo:
            return self.call("undo", dict(n=entry["n"]))
        # Schedule values are structured. Forward them without string conversion.
        return self.call("write", dict(key=key, value=d["value"], expected=str(d["expected"]),
                                       generation=d["generation"]))

    def do_write(self, d):
        return self._change(d)

    def do_undo(self, d):
        return self._change(d, undo=True)

    def do_refresh(self, d):
        return self.call("refresh", {})

    def do_pause(self, d):
        return self.call("pause", {})
