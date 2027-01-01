"""Exercise the phone UI using only an ephemeral loopback socket and synthetic frames."""
from http.client import HTTPConnection
from ipaddress import IPv4Interface
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tools.eh203_panel import wifi
from tools.eh203_panel.__main__ import Handler, Monitor, make_parser
from tools.eh203_panel.display import demo_blocks
from tools.eh203_panel.writer import Simulated


def test_wifi_requires_explicit_opt_in():
    parser = make_parser()
    assert parser.parse_args(["--demo"]).wifi is None
    assert parser.parse_args(["--demo", "--wifi"]).wifi == "auto"
    assert parser.parse_args(["--port", "COM3", "--wifi", "--read-only"]).allow_writes is False
    assert str(wifi.interface("10.47.0.2/24")) == "10.47.0.2/24"


@pytest.mark.parametrize("value", ["0.0.0.0/0", "127.0.0.1/8", "192.168.0.255/24",
                                   "203.0.113.1/24", "10.0.0.0/24", "192.168.1.1"])
def test_require_private_host_and_subnet(value):
    with pytest.raises(ValueError):
        wifi.interface(value)


def test_one_monitor_and_stop_sharing():
    preview, blocks, stamp = demo_blocks()
    mon = Monitor(None, preview, True, writes=True, sim=(Simulated(blocks), stamp))
    # Let the OS choose a loopback port. No LAN or hardware is needed.
    with patch.object(wifi, "interface", return_value=IPv4Interface("127.0.0.1/8")):
        share = wifi.PhoneShare("test", SimpleNamespace(server_port=0, monitor=mon), Handler)
    port = share.server.server_port
    host = f"127.0.0.1:{port}"

    def request(method, path, body=None):
        client = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            headers = dict(Origin="http://" + host)
            headers.update({"X-Panel": "refresh", "Content-Type": "application/json"})
            client.request(method, path, body=json.dumps(body) if body else None, headers=headers)
            response = client.getresponse()
            assert response.status == 200
            return json.loads(response.read())
        finally:
            client.close()

    with patch.object(wifi, "qr_png", return_value=None), patch.object(wifi.sys, "platform", "test"):
        share.start()
    try:
        assert share.server.monitor is mon
        assert share.allowed("127.0.0.1", {"Host": host}, "GET")
        assert not share.allowed("192.0.2.1", {"Host": host}, "GET")
        assert not share.allowed("127.0.0.1", {"Host": host}, "POST")
        entry = request("POST", "/api/write", dict(key="l1_room_setpoint", value="22",
                                                   expected="00 d7", generation=0))
        assert entry["result"] == "verified" and "before" not in entry
        assert "before" in mon.snapshot()["writes"]["journal"][0]
        state = request("GET", "/api/state")
        assert state["demo"] and "before" not in state["writes"]["journal"][0]
        assert "sharing" not in state and mon.revision == 1
        assert request("POST", "/api/undo", {"n": entry["n"]})["result"] == "verified"
        assert mon.revision == 2
        share.deadline = 0
        assert not share.active()
    finally:
        share.close()
    assert share.closed.is_set()
    assert mon.snapshot()["writes"]["enabled"]


def test_auto_sharing_follows_the_original_interface_only():
    with patch.object(wifi.sys, "platform", "darwin"), patch.object(
            wifi.subprocess, "check_output", side_effect=["10.1.2.3", "255.255.255.0",
                                                         "10.2.3.4", "255.255.255.0"]):
        share = object.__new__(wifi.PhoneShare)
        share.value = "auto"
        share.nic = wifi.interface("auto")
        assert not share.network_unchanged()
