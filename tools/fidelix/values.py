"""Decode saved Fidelix FX Modbus register words offline.

The value types follow the Fidelix Modbus TCP-IP Server commissioning guide.
Register addresses, units and point names must come from the actual application.
"""
import math
import struct
from dataclasses import dataclass


INTEGER_TYPES = {"INT": "s16", "WORD": "u16", "DINT": "s32", "DWORD": "u32"}
REAL_SCALES = {1: 0, 10: 1, 100: 2, 1000: 3, 10000: 4}


@dataclass(frozen=True)
class ValueFormat:
    type_name: str
    multiplier: int = 0

    def __post_init__(self):
        if not isinstance(self.type_name, str) or self.type_name not in (*INTEGER_TYPES, "REAL"):
            raise ValueError("Unknown FX data type")
        if type(self.multiplier) is not int or not 0 <= self.multiplier <= 32767:
            raise ValueError("Unsupported multiplier")
        if self.type_name != "REAL" and self.multiplier:
            raise ValueError("Only REAL uses the optional multiplier")

    @property
    def width(self):
        return 1 if self.type_name in {"INT", "WORD"} else 2

    def decode(self, words):
        if (not isinstance(words, (list, tuple)) or len(words) != self.width or
                any(type(w) is not int or not 0 <= w <= 0xffff for w in words)):
            raise ValueError("Unexpected register count or value")
        data = b"".join(w.to_bytes(2, "big") for w in words)
        if self.type_name == "REAL" and not self.multiplier:
            value = struct.unpack(">f", data)[0]
            if not math.isfinite(value):
                raise ValueError("Non-finite measurement")
            return value
        value = int.from_bytes(data, "big", signed=self.type_name in {"INT", "DINT", "REAL"})
        return value / self.multiplier if self.multiplier else value

    def open_hvac_format(self):
        """Return the exact Open HVAC integer format or None if custom decoding is needed."""
        kind = INTEGER_TYPES.get(self.type_name)
        decimals = 0
        if self.type_name == "REAL":
            if self.multiplier not in REAL_SCALES:
                return None
            kind = "s32"
            decimals = REAL_SCALES[self.multiplier]
        return dict(kind=kind, decimals=decimals, access="R", entity="sensor",
                    byte_order="big", word_order="big")
