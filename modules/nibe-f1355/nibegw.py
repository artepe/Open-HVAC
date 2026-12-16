"""NibeGW request/response framing and a small UDP client (stdlib only).

Clean-room implementation from the protocol description; no GPL code is copied.
Requests:  C0 <cmd> <len> <payload> <xor>   (XOR covers C0, cmd, len and payload)
Responses: 5C 00 20 <cmd> <len> <payload> <xor>  (XOR covers address..payload, not 5C;
           every 5C inside the payload is doubled)
An XOR result of 0x5C is sent as 0xC5.
"""
import socket
import time
from functools import reduce
from operator import xor

READ_REQ, READ_RESP = 0x69, 0x6A
WRITE_REQ, WRITE_RESP = 0x6B, 0x6C
SIZES = {"u8": (1, False), "s8": (1, True), "u16": (2, False), "s16": (2, True),
         "u32": (4, False), "s32": (4, True)}


def checksum(data):
    value = reduce(xor, data, 0)
    return 0xC5 if value == 0x5C else value


def request(command, payload):
    body = bytes((0xC0, command, len(payload))) + payload
    return body + bytes([checksum(body)])


def read_request(register):
    return request(READ_REQ, register.to_bytes(2, "little"))


def encode_value(raw, size):
    """Raw integer to the 4-byte write field: little-endian, zero padded (not sign extended)."""
    width, signed = SIZES[size]
    return raw.to_bytes(width, "little", signed=signed).ljust(4, b"\0")


def write_request(register, raw, size):
    if size not in ("u8", "s8", "u16", "s16"):
        raise ValueError("only 8/16-bit registers are writable here (32-bit word order is model dependent)")
    return request(WRITE_REQ, register.to_bytes(2, "little") + encode_value(raw, size))


def decode_value(data, size):
    width, signed = SIZES[size]
    return int.from_bytes(data[:width], "little", signed=signed)


def parse_responses(datagram):
    """Yield (command, payload) for every valid accessory frame; ACK/NAK bytes are skipped."""
    out, i = [], 0
    while i < len(datagram):
        if datagram[i] in (0x06, 0x15):
            i += 1
            continue
        if datagram[i] != 0x5C or i + 6 > len(datagram):
            raise ValueError("invalid NibeGW frame header")
        end = i + 6 + datagram[i + 4]
        if end > len(datagram):
            raise ValueError("truncated NibeGW frame")
        if datagram[end - 1] != checksum(datagram[i + 1:end - 1]):
            raise ValueError("invalid NibeGW checksum")
        payload = datagram[i + 5:end - 1]
        if b"\x5c" in payload.replace(b"\x5c\x5c", b""):
            raise ValueError("invalid NibeGW byte escaping")
        out.append((datagram[i + 3], payload.replace(b"\x5c\x5c", b"\x5c")))
        i = end
    return out


class Uncertain(Exception):
    """No answer arrived: the request may or may not have been carried out."""


class Denied(Exception):
    """The pump answered the write with result 0."""


class PortBusy(Exception):
    """The local UDP port is already used, typically by nibe_live.py."""


class NibeGW:
    """Send read/write requests to a NibeGW gateway and wait for the matching pump answer.

    The pump only answers when it polls the accessory, so a reply can take seconds.
    """

    def __init__(self, gateway, read_port=9999, write_port=10000, listen=("0.0.0.0", 9999), timeout=10.0):
        self.gateway, self.read_port, self.write_port, self.timeout = gateway, read_port, write_port, timeout
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind(listen)
        except OSError as error:
            self.sock.close()
            raise PortBusy(f"UDP port {listen[1]} is in use (stop nibe_live.py or use another --listen-port): {error}")

    def close(self):
        self.sock.close()

    def _drain(self):
        """Discard queued datagrams so a late answer to an earlier request is never taken as this one's.

        A write answer (0x6C) carries no register number, so this matters most for writes."""
        self.sock.setblocking(False)
        try:
            while True:
                self.sock.recvfrom(2048)
        except (BlockingIOError, InterruptedError):
            pass
        finally:
            self.sock.setblocking(True)

    def _await(self, command, match):
        deadline = time.monotonic() + self.timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise Uncertain(f"no 0x{command:02x} answer within {self.timeout:.0f} s")
            self.sock.settimeout(left)
            try:
                data, (host, _port) = self.sock.recvfrom(2048)
            except socket.timeout:
                continue
            if host != self.gateway:
                continue
            try:
                frames = parse_responses(data)
            except ValueError:
                continue
            for cmd, payload in frames:
                if cmd == command and match(payload):
                    return payload

    def read(self, register, size):
        self._drain()
        self.sock.sendto(read_request(register), (self.gateway, self.read_port))
        reg = register.to_bytes(2, "little")
        payload = self._await(READ_RESP, lambda p: len(p) >= 6 and p[:2] == reg)
        return decode_value(payload[2:6], size)

    def write(self, register, raw, size):
        self._drain()
        self.sock.sendto(write_request(register, raw, size), (self.gateway, self.write_port))
        payload = self._await(WRITE_RESP, lambda p: len(p) == 1)
        if not payload[0]:
            raise Denied(f"pump denied write to {register}")
        return True
