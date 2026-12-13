"""Serve a Flight Recorder database locally without opening a Modbus connection."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

from thermia_flight_recorder import inventory

COLUMNS = """time, fc, address, name, raw, value, unit, quality, latency_ms"""


def history(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        events = db.execute("SELECT id, time, name FROM events ORDER BY id DESC LIMIT 100")
        trend = db.execute("""
            SELECT time, value FROM samples WHERE name='compressor_rpm'
            AND quality='response_received' AND value IS NOT NULL
            ORDER BY rowid DESC LIMIT 120
        """)
        return {"events": [dict(row) for row in events],
                "rpm": [list(row) for row in trend][::-1]}


def latest(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(f"""
            SELECT {COLUMNS} FROM samples
            WHERE rowid IN (SELECT MAX(rowid) FROM samples GROUP BY fc, address)
            ORDER BY fc, address
        """)]


def mqtt_messages(rows, device):
    """Produce topic/payload pairs for an operator's local MQTT publisher."""
    for row in rows:
        key = f'fc{row["fc"]:02d}_{row["address"]}'
        topic = f"thermia/{device}/{key}"
        config = {
            "name": row["name"].replace("_", " "),
            "unique_id": f"thermia_{device}_{key}",
            "state_topic": topic,
            "value_template": "{{ value_json.value }}",
            "availability_topic": topic,
            "availability_template": "{{ value_json.availability }}",
            "device": {"identifiers": [f"thermia_{device}"], "name": f"Thermia {device}"},
        }
        if row["unit"]:
            config["unit_of_measurement"] = row["unit"]
        state = {
            "value": row["value"],
            "quality": row["quality"],
            "availability": "online" if row["value"] is not None else "offline",
            "time": datetime.fromtimestamp(row["time"], timezone.utc).isoformat(),
        }
        yield {"topic": f"homeassistant/sensor/thermia_{device}/{key}/config",
               "payload": config, "retain": True}
        yield {"topic": topic, "payload": state, "retain": True}


def serve(path, port, demo=False):
    dashboard = Path(__file__).with_name("thermia_studio.html").read_text(encoding="utf-8")
    dashboard = dashboard.replace("{{MODE}}", "DEMO · Synthetic data" if demo else "Local recorder")
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                self.reply(200, "text/html", dashboard)
            elif self.path in {"/api/map/" + v for v in ("10", "12", "14", "17.1")}:
                rows = list(inventory(self.path.split("/")[-1]))
                self.reply(200, "application/json", json.dumps(rows))
            elif self.path in ("/api/latest", "/api/history"):
                try:
                    self.reply(200, "application/json", json.dumps(latest(path) if self.path == "/api/latest" else history(path)))
                except sqlite3.Error:
                    self.reply(503, "application/json", '{"error":"recorder unavailable"}')
            else:
                self.reply(404, "application/json", '{"error":"unknown path"}')

        def reply(self, status, content_type, body):
            payload = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("serve")
    web.add_argument("--port", type=int, default=8765)
    mqtt = commands.add_parser("mqtt")
    mqtt.add_argument("--device", required=True, help="local device slug for discovery topics")
    commands.add_parser("terminal")
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.db, args.port)
        return
    rows = latest(args.db)
    if args.command == "mqtt":
        if not args.device.isascii() or not args.device.replace("-", "").replace("_", "").isalnum():
            parser.error("--device must contain only ASCII letters, numbers, underscores or hyphens")
        for message in mqtt_messages(rows, args.device):
            print(json.dumps(message))
    else:
        for row in rows:
            value = row["value"] if row["value"] is not None else row["raw"]
            print(f'FC{row["fc"]:02d}/{row["address"]:<4} {row["name"]:<35} '
                  f'{str(value):>12} {row["unit"]:<5} {row["quality"]}')


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, sqlite3.Error) as error:
        raise SystemExit(str(error))
