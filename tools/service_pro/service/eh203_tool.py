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
        self.serial = None
        atexit.register(self.stop_child)

    # ---- child process -----------------------------------------------------------
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop_child(self):
        proc, self.proc, self.http = self.proc, None, None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def start_child(self, serial, writes):
        if not (self.root / "tools" / "eh203_panel" / "__main__.py").exists():
            raise ValueError("The EH-203 panel is missing from this Studio build")
        args = [self.python, "-B", "-u", "-m", "tools.eh203_panel", "--port", serial, "--http", "0",
                "--idle", str(IDLE), "--journal", str(self.data / "eh203-writes.jsonl")]
        args.append("--allow-writes" if writes else "--read-only")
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
                log = (self.data / "eh203-panel.log").open("a", encoding="utf-8")
                threading.Thread(target=self._drain, args=(proc, log), daemon=True).start()
                return
        proc.kill()
        raise ValueError("The EH-203 panel did not start: " + (line.strip() or "no output"))

    @staticmethod
    def _drain(proc, log):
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
            conn.request("POST" if body is not None or path != "state" else "GET", "/api/" + path, data, headers)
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
        return fn(d or {})

    def do_ports(self, d):
        from serial.tools.list_ports import comports
        ports = []
        for p in comports():
            if p.device.startswith("/dev/cu.") and ("Bluetooth" in p.device or "debug" in p.device):
                continue
            ports.append(dict(device=p.device, description=p.description or "", vid=p.vid, pid=p.pid))
        return dict(ports=ports, running=self.running(), serial=self.serial if self.running() else None)

    def do_start(self, d):
        serial = str(d.get("port", "")).strip()
        if not PORT_PATTERN.match(serial):
            raise ValueError("Select the serial port of the EH-203 adapter")
        writes = d.get("writes", True) is True
        with self.lock:
            if self.running():
                self.stop_child()
            self.start_child(serial, writes)
        self.call("refresh", {})  # start polling now
        return self.do_state({})

    def do_stop(self, d):
        with self.lock:
            self.stop_child()
        return dict(running=False)

    def do_state(self, d):
        if not self.running():
            return dict(running=False)
        state = self.call("state")
        return dict(state, running=True, serial=self.serial, panel_port=self.http)

    def do_write(self, d):
        return self.call("write", dict(key=str(d["key"]), value=str(d["value"]), expected=str(d["expected"]),
                                       generation=d.get("generation")))

    def do_undo(self, d):
        return self.call("undo", dict(n=int(d["n"])))

    def do_refresh(self, d):
        return self.call("refresh", {})

    def do_pause(self, d):
        return self.call("pause", {})
