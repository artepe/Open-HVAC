"""Selected NIBE S1255 registers over Modbus TCP, serialized by Station.

Source: NIBE Modbus S-Series, pp. 7 and 12, 2023 edition
https://installer.nibe.eu/download/18.47aa975e18a8b43315f342c/1696946129027/Modbus%20S-Series.pdf
Register numbers are the PDU addresses. No 30001/40001 reference offset.
"""
from contextlib import suppress
import ipaddress
import socket
import struct
import time

from gateway import GatewayError, _NETWORKS

_PORT = 502
_TIMEOUT = 3.0
_TEMPERATURES = {
    2014: "Hot water start BT5",
    1: "Outdoor temperature",
    5: "Supply temperature S1",
    7: "Return temperature",
    8: "Hot water top",
    9: "Hot water charging",
    10: "Brine in",
    11: "Brine out",
    12: "Condenser supply",
    13: "Discharge gas",
    14: "Liquid line",
    16: "Suction gas",
    39: "External supply",
    86: "Compressor temperature",
}
POINTS = {reg: dict(title=title, fc=4, size="s16", factor=10, unit="°C")
          for reg, title in _TEMPERATURES.items()}
POINTS.update({
    34: dict(title="Minimum supply", fc=3, size="s16", factor=10, unit="°C"),
    38: dict(title="Maximum supply", fc=3, size="s16", factor=10, unit="°C"),
    40: dict(title="Flow BF1", fc=4, size="s16", factor=10, unit="l/min"),
    96: dict(title="Brine pump mode", fc=4, size="s8", factor=1, unit=""),
    853: dict(title="Heating pump mode", fc=4, size="s8", factor=1, unit=""),
    2196: dict(title="Reversing valve", fc=4, size="s16", factor=1, unit=""),
    1046: dict(title="Compressor frequency", fc=4, size="u16", factor=10, unit="Hz"),
    1100: dict(title="Compressor running", fc=4, size="u8", factor=1, unit="",
               states={"0": "stopped", "1": "running"}),
    1102: dict(title="Heating medium pump GP1", fc=4, size="u8", factor=1, unit="%"),
    1104: dict(title="Brine pump GP2", fc=4, size="u8", factor=1, unit="%"),
    18: dict(title="Degree minutes", fc=3, size="s16", factor=10, unit=""),
    26: dict(title="Heating curve S1", fc=3, size="s8", factor=1, unit="",
             raw_min=0, raw_max=15, max_step_raw=1),
    30: dict(title="Heating curve offset S1", fc=3, size="s8", factor=1, unit="",
             raw_min=-10, raw_max=10, max_step_raw=1),
    56: dict(title="Hot water demand", fc=3, size="s8", factor=1, unit="",
             raw_min=0, raw_max=4, allowed_raw=[0, 1, 2, 4]),
})
EDITABLE = (26, 30, 56)


def _decode(reg, word):
    size = POINTS[reg]["size"]
    if size == "s16":
        value = struct.unpack(">h", word)[0]
        if value != -32768:
            return value
    elif size == "u16":
        value = int.from_bytes(word, "big")
        if value != 65535:
            return value
    elif size == "u8":
        if word[0] == 0 and word[1] <= (1 if reg == 1100 else 100):
            return word[1]
    elif size == "s8":
        # The low byte carries the signed value. Accept both zero padding
        # and a sign-extended high byte for negative readings.
        value = struct.unpack("b", word[1:])[0]
        if value != -128 and (word[0] == 0 or (word[0] == 255 and value < 0)):
            return value
    raise GatewayError(f"Missing or invalid value in S1255 register {reg}.")


def _receive(sock, count, deadline):
    data = bytearray()
    while len(data) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout("Modbus response timed out")
        sock.settimeout(remaining)
        part = sock.recv(count - len(data))
        if not part:
            raise GatewayError("The pump closed the connection before the complete Modbus reply.")
        data.extend(part)
    return bytes(data)


class S1255:
    # Selected by the user. Reading a common Modbus register does not identify a model.
    identity = "S1255"
    firmware = None

    def __init__(self, ip, unit=1):
        try:
            address = ipaddress.IPv4Address(str(ip))
        except ValueError as exc:
            raise GatewayError("Enter the pump's local IPv4 address.") from exc
        if not any(address in net for net in _NETWORKS) or address.packed[-1] in (0, 255):
            raise GatewayError("Use a private unicast IPv4 address for the pump.")
        if type(unit) is not int or not 1 <= unit <= 247:
            raise GatewayError("The Modbus unit ID must be an integer from 1 to 247.")
        self.ip, self.unit = str(address), unit
        self.samples = {}
        self._sock = None
        self._transaction = 0
        self._closed = False

    def poll(self):
        """Modbus supplies data only on explicit reads."""

    def _disconnect(self):
        sock, self._sock = self._sock, None
        if sock is not None:
            sock.close()

    def close(self):
        self._closed = True
        try:
            self._disconnect()
        except OSError as exc:
            raise GatewayError(f"Cannot close Modbus connection: {exc}") from exc

    def _exchange(self, fc, reg, value):
        if self._closed:
            raise GatewayError("The Modbus session is closed.")
        self._transaction = self._transaction % 65535 + 1
        request = struct.pack(">HHHBBHH", self._transaction, 0, 6, self.unit, fc, reg, value)
        try:
            if self._sock is None:
                self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sock.settimeout(_TIMEOUT)
                self._sock.connect((self.ip, _PORT))
            self._sock.settimeout(_TIMEOUT)
            self._sock.sendall(request)
            deadline = time.monotonic() + _TIMEOUT
            header = _receive(self._sock, 7, deadline)
            transaction, protocol, length, unit = struct.unpack(">HHHB", header)
            if ((transaction, protocol, unit) != (self._transaction, 0, self.unit)
                    or length not in (3, 6 if fc == 6 else 5)):
                raise GatewayError("Unexpected Modbus transaction, protocol, unit or reply length.")
            pdu = _receive(self._sock, length - 1, deadline)
            if len(pdu) == 2 and pdu[0] == (fc | 0x80):
                raise GatewayError(f"Modbus exception {pdu[1]} for register {reg}.")
            if fc == 6:
                if pdu != request[7:]:
                    raise GatewayError("The pump did not echo the requested register and value.")
            elif len(pdu) != 4 or pdu[:2] != bytes([fc, 2]):
                raise GatewayError("Malformed Modbus read response.")
            return pdu[2:]
        except (OSError, GatewayError) as exc:
            # Drop this stream and any trailing bytes. Never repeat the request.
            with suppress(OSError):
                self._disconnect()
            raise GatewayError(f"S1255 communication failed: {exc}") from exc

    def read(self, reg, size):
        if type(reg) is not int or reg not in POINTS or size != POINTS[reg]["size"]:
            raise GatewayError("Unknown S1255 register or invalid register size.")
        self.samples.pop(reg, None)
        raw = _decode(reg, self._exchange(POINTS[reg]["fc"], reg, 1))
        self.samples[reg] = raw, time.monotonic()
        return raw

    def write(self, reg, raw, size):
        if type(reg) is not int or reg not in EDITABLE or size != POINTS[reg]["size"]:
            raise GatewayError("Register or data type not allowed for writing.")
        point = POINTS[reg]
        if (type(raw) is not int or not point["raw_min"] <= raw <= point["raw_max"]
                or ("allowed_raw" in point and raw not in point["allowed_raw"])):
            raise GatewayError(f"Invalid value for register {reg}.")
        # Station checks the step against a fresh read and verifies the write
        # with another read. The single-register echo cannot confirm the new value.
        self.samples.pop(reg, None)
        # Sign-extend the s8 value into the 16-bit FC06 register (-1 is 0xFFFF).
        # This follows CoilDataEncoderModbus.encode_raw_value in
        # https://github.com/yozik04/nibe/blob/master/nibe/connection/encoders.py
        self._exchange(6, reg, raw & 0xFFFF)
        return True
