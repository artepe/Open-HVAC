"""Offline, single-value XDR encoder. No socket or transport."""
import math
import re
import struct
from .rpc import opaque, words

UNSIGNED = {2: 8, 3: 16, 4: 32, 29: 32}
SIGNED = {5: 8, 6: 16, 7: 32}
FORBIDDEN = re.compile(r"[\x00-\x1f\x7f;]|![0-9]+~")
MAX_TEXT = 0x3FB


def text(value):
    """String arm: xdr_string(value) followed by the stored length as an XDR u_short.

    The stored length is encoded separately from the XDR string. Empty text has length 0.
    """
    if FORBIDDEN.search(value):
        raise ValueError("control character, ';' or property header in text")
    raw = value.encode("ascii")
    if len(raw) > MAX_TEXT:
        raise ValueError("text longer than controller writer limit")
    return opaque(raw) + words(len(raw))


def encode(dtype, value):
    if dtype == 1 and type(value) is bool:
        return words(int(value))
    if dtype in UNSIGNED and type(value) is int and 0 <= value < 2 ** UNSIGNED[dtype]:
        return words(value)
    if dtype in SIGNED and type(value) is int:
        limit = 2 ** (SIGNED[dtype] - 1)
        if -limit <= value < limit:
            return struct.pack("!i", value)
    if dtype in (8, 9) and type(value) in (float, int) and math.isfinite(value):
        return struct.pack("!f" if dtype == 8 else "!d", value)
    if dtype == 10 and isinstance(value, str):
        return text(value)
    raise ValueError("value incompatible with wire type")


def draft(obj, prop, index, dtype, before, after):
    def payload(value):
        # Candidate field order for the experimental property-write operation.
        prefix = words(obj, prop, index, 0, 16, 0, 0, 1, dtype)
        return (prefix + encode(dtype, value) + words(0)).hex()
    return dict(status="EXPERIMENTAL", offline=True, before=before, after=after,
                candidate=payload(after), inverse=payload(before))
