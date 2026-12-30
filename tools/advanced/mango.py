"""Mango R290 via existing Mango Adaptive and Tuya Local entities in the user's Home Assistant."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import http.client
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

ADAPTIVE = re.compile(r"(number|switch|select)\.mango_adaptive_[a-z0-9_]+")
RAW = re.compile(r"number\.mango_tuya_local_[a-z0-9_]+_raw")
RESTRICTED = re.compile(r"alarm|protect|exh|cond.?up|evap.?down|oil|cur.?lmt|load.?t|blockage|press|"
                        r"defro|anti.?freez|high|low.?p|hp\b|lp\b|eev|evi|test|override|reset|bypass", re.I)


def endpoint(url):
    address = urlsplit(url)
    local = address.scheme == "http" and address.hostname in ("127.0.0.1", "::1", "localhost")
    if (not address.hostname or address.scheme != "https" and not local or address.username is not None
            or address.path not in ("", "/") or address.query or address.fragment or address.port == 0):
        raise ValueError("Supply the Home Assistant HTTPS origin or a loopback URL")
    return address


def client(address, token):
    if not token or not token.isascii() or not token.isprintable():
        raise ValueError("A Home Assistant token is required")
    connection = http.client.HTTPSConnection if address.scheme == "https" else http.client.HTTPConnection

    def request(path, payload=None):
        # Direct connection. Never follow a redirect with the bearer header.
        conn = connection(address.hostname, address.port, timeout=20)
        try:
            body = json.dumps(payload, allow_nan=False) if payload is not None else None
            conn.request("GET" if body is None else "POST", "/api/" + path, body,
                         {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            result = conn.getresponse()
            if result.status != 200:
                raise ValueError(f"Home Assistant returned HTTP {result.status}")
            return json.loads(result.read())
        finally:
            conn.close()

    return request


def supported(key):
    return bool(ADAPTIVE.fullmatch(key) or RAW.fullmatch(key))


def number(value):
    if not re.fullmatch(r"-?\d{1,12}(\.\d{1,9})?", str(value)):
        raise ValueError("Expected a finite decimal value")
    return Decimal(str(value))


def checked(row, key, expected, target):
    if not supported(key) or row["entity_id"] != key:
        raise ValueError("Select exactly one Mango setting")
    attr, old = row["attributes"], row["state"]
    if old in ("unknown", "unavailable") or RESTRICTED.search(key + " " + attr.get("friendly_name", "")):
        raise ValueError("Setting unavailable or restricted")
    domain = key.split(".")[0]
    if domain == "number":
        current, expected, target = map(number, (old, expected, target))
        low, high, step = (number(attr[k]) for k in ("min", "max", "step"))
        if step <= 0 or any(not low <= v <= high or (v - low) % step for v in (current, target)):
            raise ValueError("Check the range and step reported by Home Assistant")
        if RAW.fullmatch(key):
            if (type(attr.get("parameter_group")) is not int or attr["parameter_group"] != 0
                    or attr.get("communication_state") != "connected" or not attr.get("parameter_id")
                    or not math.isfinite(float(attr.get("data_received_at") or 0))
                    or float(attr.get("data_received_at") or 0) <= 0
                    or any(v != int(v) for v in (current, target))):
                raise ValueError("Only connected, timestamped User Para settings in whole raw units")
        action, data = "set_value", {"value": float(target)}
    else:
        current = old
        options = ["on", "off"] if domain == "switch" else attr.get("options")
        if not isinstance(options, list) or old not in options or target not in options:
            raise ValueError("Unknown switch or selection option")
        action, data = ("turn_" + target, {}) if domain == "switch" else ("select_option", {"option": target})
    if current != expected or current == target:
        raise ValueError("Original value changed or requested value is unchanged")
    return f"services/{domain}/{action}", dict(entity_id=key, **data)


def change(request, key, expected, target, record):
    if not supported(key):
        raise ValueError("Select one Mango setting")
    path = "states/" + key
    before = request(path)
    action, data = checked(before, key, expected, target)
    record("attempt")
    if request(path) != before:
        raise ValueError("State changed during review")
    request(action, data)
    raw = RAW.fullmatch(key)
    for _ in range(45 if raw else 10):
        row = request(path)
        if row["entity_id"] != key:
            raise ValueError("Unexpected entity in readback")
        same = (number(row["state"]) == number(target) if key.startswith("number.") else row["state"] == target)
        if same and (not raw or (row["attributes"].get("communication_state") == "connected"
                                 and row["attributes"]["parameter_id"] == before["attributes"]["parameter_id"]
                                 and float(row["attributes"]["data_received_at"]) >
                                 float(before["attributes"]["data_received_at"]))):
            record("readback")
            return row["state"]
        time.sleep(1)
    raise OSError("Unconfirmed change")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("list", "read", "set"))
    parser.add_argument("url")
    parser.add_argument("entity", nargs="?")
    parser.add_argument("--expect")
    parser.add_argument("--value")
    parser.add_argument("--confirm")
    parser.add_argument("--journal", type=Path)
    a = parser.parse_args()
    if a.action == "list" and a.entity or a.action != "list" and not supported(a.entity or ""):
        parser.error("Use list without an entity, read or set with one Mango entity")
    args = a.expect, a.value, a.journal, a.confirm
    if a.action == "set":
        if not all(args) or a.confirm != "Mango-R290":
            parser.error("Specify --expect, --value, --journal and --confirm Mango-R290")
    elif any(x is not None for x in args):
        parser.error("Only set accepts change options")
    if not sys.stdin.isatty():
        parser.error("Use an interactive terminal for the Home Assistant token")
    try:
        address = endpoint(a.url)
        request = client(address, getpass.getpass("Home Assistant access token (session only): ").strip())
        if a.action != "set":
            rows = request("states") if a.action == "list" else [request("states/" + a.entity)]
            for row in rows:
                key = row["entity_id"]
                if supported(key) and (not a.entity or a.entity == key):
                    attrs = row.get("attributes", {})
                    print(key, json.dumps(row["state"]), json.dumps({k: attrs[k] for k in
                          ("min", "max", "step", "unit_of_measurement", "options", "parameter_group") if k in attrs}))
            return

        def record(phase):
            event = dict(time=datetime.now(timezone.utc).isoformat(), phase=phase, entity=a.entity,
                         expected=a.expect, requested=a.value)
            flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(a.journal, flags, 0o600), "a", encoding="utf-8") as file:
                file.write(json.dumps(event) + "\n")
                file.flush()
                os.fsync(file.fileno())

        print("Home Assistant readback", change(request, a.entity, a.expect, a.value, record))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, http.client.HTTPException) as err:
        parser.error(f"{err}. Verify the actual state before any further operation")


if __name__ == "__main__":
    main()
