"""A reproducible, entirely synthetic service visit through the real file readers."""
from io import StringIO
import json

from tools.daikin.recording import demo, record
from tools.fidelix import ALARM_HEADER

from . import daikin, fidelix, thermia


def _scan(supply, brine):
    def temperature(address, word):
        if word is None:
            return dict(fc=4, address=address, raw=None, value=None, status="timeout")
        return dict(fc=4, address=address, raw=f"{word:04x}", value=word / 100, status="ok")

    return StringIO(json.dumps({
        "map": "12",
        "readings": [temperature(12, supply), temperature(10, brine), temperature(11, 120)],
    }))


def sample_visit():
    csv = StringIO()
    record(demo(), csv, "demo", verbose=False)
    csv.seek(0)
    alarms = StringIO(
        ";".join(ALARM_HEADER) + "\n"
        "Demo;01.01.2026 12:00:00;A;;Hälytys;Auto;Kuitattu;;;\n"
        "Demo;01.01.2026 12:00:00;B;;Normaali;Auto;Kuittaamatta;;;\n"
    )
    measurements = StringIO(
        "pistetunnus;selite;2026-01-01 11:00:00 EET;2026-01-01 12:00:00 EET\n"
        "A;;18,0 °C Auto;19,0 °C Auto\n"
        "B;;40 % Käsi;40 % Auto\n"
    )
    devices = [
        daikin(csv),
        thermia(_scan(3810, 320), _scan(3940, None)),
        fidelix(alarms, measurements),
    ]
    for device in devices:
        device["simulated"] = True
    return devices
