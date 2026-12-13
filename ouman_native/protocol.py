"""Wire codec for the native Ouman low-byte ID range."""
from __future__ import annotations

STX = 0x02
READ = 0x81
ACK = 0x06
REJECTIONS = (bytes.fromhex("02 05 02 00 FF 06"), bytes.fromhex("02 01 02 00 FF 02"))


class ProtocolError(ValueError):
    """Invalid or unexpected response to a read."""


class Rejected(ProtocolError):
    """The controller explicitly rejected an ID."""


def checksum(body: bytes) -> int:
    return sum(body) & 0xFF


def read_request(address: int) -> bytes:
    if type(address) is not int or not 0 <= address <= 255:
        raise ValueError("Ouman native read ID must be an integer from 0 to 255")
    body = bytes((READ, 2, 0, address))
    return bytes((STX,)) + body + bytes((checksum(body),))


def read_response(frame: bytes, address: int, *, alternate_status: int | None = None) -> bytes:
    if len(frame) < 6 or frame[0] != STX or frame[2] + 4 != len(frame):
        raise ProtocolError("Invalid response framing or length")
    if checksum(frame[1:-1]) != frame[-1]:
        raise ProtocolError("Invalid response checksum")
    if frame in REJECTIONS:
        raise Rejected(f"Controller rejected ID {address}")
    if frame[1] not in (ACK, alternate_status):
        raise ProtocolError(f"Unexpected response status 0x{frame[1]:02X}")
    if frame[3:5] != bytes((0, address)):
        raise ProtocolError("Response ID differs from request")
    if frame[2] <= 2:
        raise ProtocolError("Read acknowledgement contains no data")
    return frame[5:-1]
