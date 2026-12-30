"""Local Ouflex design editor. Simulate internal points only, with no controller transport."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import secrets
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/service_pro/service"))
import ouflex_app as compiler  # noqa: E402
from ouflex_plant import Plant, fits  # noqa: E402

EXAMPLE = ROOT / "docs/ouman/ouflex/compiler/three-circuits.json"
MAX_BYTES = 512 * 1024


def run(request):
    """Compile the submitted design from scratch, without reading any supplied path."""
    if not isinstance(request, dict) or set(request) != {"source", "outdoor", "seconds"}:
        raise ValueError("Provide a design, outdoor temperature and duration")
    source, outdoor, seconds = request["source"], request["outdoor"], request["seconds"]
    if not isinstance(source, str) or not source or len(source.encode()) > MAX_BYTES:
        raise ValueError("Choose a JSON design up to 512 KiB")
    if type(outdoor) not in (int, float) or not -40 <= outdoor <= 40:
        raise ValueError("Use an outdoor temperature from −40 to 40 °C")
    if type(seconds) is not int or seconds not in (60, 120, 300):
        raise ValueError("Choose a 60, 120 or 300 second trial")
    design = compiler.parse(source)
    if not isinstance(design, dict) or design.get("schema") != 3:
        raise ValueError("Load a schema 3 design. Use the compiler command for graph files")
    app = compiler.compile_design(design)
    report = app.report()
    if not report["draft"] or report["physical_pins"]:
        raise ValueError("Studio runs internal points only")
    trial = compiler.Trial(app)
    plant = Plant(trial, outdoor) if fits(app.design) else None
    traces = ["L1Setpoint", "L1Supply", "L2Setpoint", "L2Supply"] if plant else list(design.get("outputs", {}))[:4]
    samples, events, previous = [], [], set()
    for second in range(1, seconds + 1):
        (plant or trial).run(1)
        active = set(trial.active())
        events.extend({"time": second, "name": name, "active": name in active} for name in sorted(previous ^ active))
        previous = active
        if second == 1 or second % (seconds // 60) == 0:
            samples.append([second, *(round(trial.read(k), 3) for k in traces)])
    result = dict(plant=bool(plant), blocks=report["blocks"], registers=report["registers"],
                  unused=report["unused"], approximate=report["approximate"], traces=traces, samples=samples,
                  events=events[-50:], eventCount=len(events), active=sorted(previous),
                  outputs={k: trial.read(k) for k in design.get("outputs", {})})
    if not all(math.isfinite(x) for sample in samples for x in sample):
        raise ValueError("Non-finite simulation result")
    return result


class Editor(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass

    def send(self, code, payload):
        page = isinstance(payload, bytes)
        body = payload if page else json.dumps(payload, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
                         if not page else self.server.policy)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        return (self.headers.get("Host") == self.server.host and
                self.headers.get("X-Open-HVAC") == self.server.key and
                self.headers.get("Origin", self.server.origin) == self.server.origin)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send(403, {})
        if self.path == "/":
            return self.send(200, self.server.page)
        if self.path == "/example" and self.authorized():
            return self.send(200, {"source": EXAMPLE.read_text(encoding="utf-8")})
        self.send(404, {})

    def do_POST(self):
        if (self.path != "/trial" or not self.authorized() or self.headers.get("Origin") != self.server.origin
                or self.headers.get_content_type() != "application/json"):
            return self.send(403, {})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BYTES * 2:
                return self.send(413, {"error": "Choose a smaller design"})
            payload = compiler.parse(self.rfile.read(length).decode("utf-8"))
            if not self.server.trial.acquire(blocking=False):
                return self.send(409, {"error": "A simulation is already running. Wait for it to finish."})
            try:
                result = run(payload)
            finally:
                self.server.trial.release()
            self.send(200, result)
        except (ValueError, KeyError, TypeError, IndexError, RecursionError, ArithmeticError, AttributeError) as err:
            self.send(400, {"error": str(err)[:550] or "Check the selected design"})


def server():
    http = ThreadingHTTPServer(("127.0.0.1", 0), Editor)
    http.trial = threading.Lock()
    http.host = f"127.0.0.1:{http.server_port}"
    http.origin = "http://" + http.host
    http.key = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(24)
    http.policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
                   "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    html = Path(__file__).with_name("studio.html").read_text(encoding="utf-8")
    http.page = html.replace("__NONCE__", nonce).encode()
    return http


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="Print the local link only")
    args = parser.parse_args()
    with server() as http:
        url = f"{http.origin}/#{http.key}"
        print(f"Open-HVAC Advanced • local simulation only\n{url}\nCtrl+C stops Studio", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
