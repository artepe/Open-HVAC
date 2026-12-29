"""One synchronous F1355 NibeGW session. Only the owner calls poll/read/write."""
import ipaddress
from pathlib import Path
import re
import socket
import sys
import time

_HERE = Path(__file__).resolve().parent
_DRIVER = _HERE if (_HERE / "nibegw.py").exists() else _HERE.parents[1] / "modules" / "nibe-f1355"
sys.path.insert(0, str(_DRIVER))
import nibe_live
import nibe_write
import nibegw

_SETTINGS = {int(reg): point for reg, point in nibe_write.ALLOWLIST.items()}
# Two additional observed LOG.SET registers (docs/NIBE_F1355_PASSIVE_RS485_RESEARCH.md).
POINTS = {**nibe_live.REGISTERS, **_SETTINGS,
          43009: dict(label="Calculated supply S1", factor=10, unit="°C", size="s16"),
          43091: dict(label="Internal electric addition steps", factor=1, unit="", size="u8")}
_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


class GatewayError(RuntimeError):
    """No automatic retries. If a write was sent, confirm the outcome separately."""


def _value(reg, data):
    point = POINTS[reg]
    size = point["size"]
    raw = nibegw.decode_value(data, size)
    width, signed = nibegw.SIZES[size]
    missing = -(1 << (8 * width - 1)) if signed else (1 << (8 * width)) - 1
    if raw != missing and (point.get("entity_type") != "binary_sensor" or raw in (0, 1)):
        return raw
    return None


def _table(payload):
    """Keep raw units, including for settings not present in nibe_live.REGISTERS."""
    if len(payload) % 4:
        return {}
    words = {}
    for i in range(0, len(payload), 4):
        reg = int.from_bytes(payload[i:i + 2], "little")
        word = payload[i + 2:i + 4]
        if reg == 0xFFFF:
            continue
        if reg in words and words[reg] != word:
            return {}
        words[reg] = word
    points = {}
    for reg, word in words.items():
        if reg not in POINTS:
            continue
        if nibegw.SIZES[POINTS[reg]["size"]][0] == 4:
            if reg + 1 not in words:
                continue
            word += words[reg + 1]
        points[reg] = _value(reg, word)
    return points


class Gateway:
    def __init__(self, ip):
        try:
            address = ipaddress.IPv4Address(str(ip))
        except ValueError as exc:
            raise GatewayError("Enter the gateway's local IPv4 address.") from exc
        if not any(address in net for net in _NETWORKS) or address.packed[-1] in (0, 255):
            raise GatewayError("Use a private unicast IPv4 address for NibeGW.")
        self.ip = str(address)
        self.identity = self.firmware = self._fault = None
        self.samples = {}
        try:
            self._client = nibegw.NibeGW(self.ip)
        except (nibegw.PortBusy, OSError) as exc:
            raise GatewayError(f"Cannot open UDP port 9999: {exc}") from exc

    def close(self):
        try:
            self._client.close()
        except OSError as exc:
            raise GatewayError(str(exc)) from exc

    def _identify(self, payload):
        if len(payload) < 4:
            return
        model = payload[3:].decode("ascii", errors="replace").strip("\x00 ").upper()
        firmware = int.from_bytes(payload[1:3], "big")
        if not re.fullmatch(r"F1355(?:-[0-9]+)?", model) or (
            self.identity and (model, firmware) != (self.identity, self.firmware)
        ):
            self._fault = "Unexpected pump model or firmware change. Check the F1355 gateway and reconnect."
            self.identity = self.firmware = None
            self.samples.clear()
            raise GatewayError(self._fault)
        self.identity, self.firmware = model, firmware

    def _store(self, reg, raw):
        if raw is None:
            self.samples.pop(reg, None)
        else:
            self.samples[reg] = raw, time.monotonic()

    def _receive(self):
        packet, (host, _) = self._client.sock.recvfrom(65535)
        if host != self.ip:
            return []
        try:
            frames = [(cmd, data) for addr, cmd, data in nibe_live.frames(packet)
                      if addr == b"\x00\x20"]
        except ValueError:
            return []
        # Check *all* announcements before acting on any reply in this datagram.
        for cmd, data in frames:
            if cmd == 0x6D:
                self._identify(data)
        if self.identity:
            for cmd, data in frames:
                if cmd == 0x68:
                    for reg, raw in _table(data).items():
                        self._store(reg, raw)
        return frames

    def poll(self):
        """Consume queued telemetry and discard late replies. Return False if still busy."""
        if self._fault:
            raise GatewayError(self._fault)
        try:
            self._client.sock.setblocking(False)
            for _ in range(64):
                self._receive()
        except BlockingIOError:
            return True
        except OSError as exc:
            raise GatewayError(f"Cannot receive from NibeGW: {exc}") from exc
        return False

    def _exchange(self, request, port, command, match):
        if not self.poll():
            raise GatewayError("UDP queue is busy. No request sent.")
        if not self.identity:
            raise GatewayError("Waiting for F1355 product information from NibeGW.")
        try:
            sock = self._client.sock
            sock.sendto(request, (self.ip, port))
            deadline = time.monotonic() + self._client.timeout
            while (remaining := deadline - time.monotonic()) > 0:
                sock.settimeout(remaining)
                for cmd, payload in self._receive():
                    if cmd == command and match(payload):
                        return payload
        except socket.timeout:
            pass
        except OSError as exc:
            raise GatewayError(f"NibeGW communication failed: {exc}") from exc
        raise GatewayError("No matching NibeGW reply. Check the pump before any further changes.")

    def read(self, reg, size):
        if type(reg) is not int or reg not in POINTS or size != POINTS[reg]["size"]:
            raise GatewayError("Unknown F1355 register or invalid register size.")
        response = self._exchange(nibegw.read_request(reg), self._client.read_port, nibegw.READ_RESP,
                                  lambda p: len(p) == 6 and p[:2] == reg.to_bytes(2, "little"))
        raw = _value(reg, response[2:])
        self._store(reg, raw)
        if raw is None:
            raise GatewayError(f"Register {reg} is unavailable.")
        return raw

    def write(self, reg, raw, size):
        if type(reg) is not int or reg not in _SETTINGS or size != _SETTINGS[reg]["size"]:
            raise GatewayError("Register or data type not allowed for writing.")
        point = _SETTINGS[reg]
        if (type(raw) is not int or not point["raw_min"] <= raw <= point["raw_max"]
                or ("allowed_raw" in point and raw not in point["allowed_raw"])):
            raise GatewayError(f"Invalid value for register {reg}.")
        reply = self._exchange(nibegw.write_request(reg, raw, size), self._client.write_port,
                               nibegw.WRITE_RESP, lambda p: p in (b"\x00", b"\x01"))
        if reply == b"\x00":
            raise GatewayError(f"The pump rejected the write to register {reg}.")
        # Acknowledgement has no register number. Let the caller read back the value.
        return True
