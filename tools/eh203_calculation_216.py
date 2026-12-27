"""Offline decoding of EH-203 2.16 calculation replies. No serial I/O."""

from __future__ import annotations

_FIELDS = {
    "L1": dict(curve=0, room=1, night=4, autumn=6, outdoor_delay=7, high_limit=9,
               low_limit=10, return_effect=11, shift=13, target=14),
    "L2": dict(curve=15, room=16, night=19, autumn=21, outdoor_delay=22, high_limit=23,
               low_limit=24, shift=25, target=26),
}


def _payload(frame: bytes, index: int, width: int) -> bytes:
    if (len(frame) != width + 6 or frame[0] != 2 or frame[1] & 0x81
            or frame[2:5] != bytes([width + 2, 0, index])
            or sum(frame[1:-1]) % 256 != frame[-1]):
        raise ValueError(f"Bad native read reply for ID {index}")
    return frame[5:-1]


def decode(identity: bytes, calculation: bytes, modes: bytes | None = None,
           digital: bytes | None = None) -> dict:
    """Pass complete ID 1, 15 and optional 42, 45 replies from one stable interval.

    Differences can reflect a pending update, rounding, standby or an unmodelled term.
    A zero difference alone cannot establish that the controller has settled.
    """
    if _payload(identity, 1, 31)[4:18] != b"203\x00\xd8Sep 16 10":
        raise ValueError("Expected EH-203 2.16 / Sep 16 10")

    data = _payload(calculation, 15, 31)
    state = _payload(modes, 42, 2) if modes is not None else None
    result = {"build": "EH-203 2.16 / Sep 16 10", "status_byte": calculation[1]}
    for channel, offsets in _FIELDS.items():
        terms = {}
        for name, pos in offsets.items():
            value = data[pos]
            if name not in ("curve", "target") and value >= 128:
                value -= 256
            terms[name] = value
        target = terms.pop("target")
        diff = target - sum(terms.values())
        mode = None if state is None else (state[1] >> (4 if channel == "L2" else 0)) & 15
        if mode == 3:
            quality = "standby"
        elif mode not in (0, 2):
            quality = "mode_unknown"
        elif diff:
            quality = "unexplained_or_updating"
        else:
            quality = "terms_add_up"
        result[channel] = dict(mode_code=mode, target_c=target, terms_c=terms,
                               difference_c=diff, quality=quality)

    known = {i for offsets in _FIELDS.values() for i in offsets.values()}
    result["unmapped_nonzero"] = {i: v for i, v in enumerate(data) if v and i not in known}
    if digital is not None:
        word = int.from_bytes(_payload(digital, 45, 2), "big")
        names = ("input1", "input2", "input3", "relay1", "relay2")
        result["digital_bits"] = {name: bool(word & (1 << i)) for i, name in enumerate(names)}
    return result


def estimate_at_zero(left: tuple[int, int], right: tuple[int, int]) -> int:
    """Estimate the ID 15 curve term at the missing outdoor sensor fallback.

    Supply the two (outdoor, supply) points bracketing 0 °C. This is a
    bench model for decreasing segments on 2.16. It excludes shifts,
    drying, limits, standby and other influences on the final target.
    """
    x0, y0 = left
    x1, y1 = right
    if not all(type(v) is int for v in (x0, y0, x1, y1)):
        raise ValueError("Expected integer curve coordinates")
    if not (-20 <= x0 <= 0 <= x1 <= 20 and x0 < x1 and 5 <= y1 < y0 <= 120):
        raise ValueError("Expected a decreasing segment spanning zero")
    drop_tenths = 10 * (y0 - y1) * (-x0) // (x1 - x0)
    return (10 * y0 - drop_tenths + 5) // 10


def estimate_curve(points: list[tuple[int, int]], outdoor: float) -> int:
    """Estimate the ID 15 curve term, offset 0 or 15, at an outdoor temperature in °C.

    `points` are the (outdoor, supply) points in use, coldest first: 1, 3 and 5 of a
    three-point curve, otherwise all five. The controller rounds the outdoor temperature
    to a whole degree first, halves away from zero, and the curve goes on in a straight
    line past its outer points. The supply limits are separate terms, not applied here.
    """
    if len(points) < 2 or any(a[0] >= b[0] or a[1] < b[1] for a, b in zip(points, points[1:])):
        raise ValueError("Expected points from cold to warm that do not rise")
    x = (round(abs(outdoor) * 100) + 50) // 100
    x = -x if outdoor < 0 else x
    (x0, y0), (x1, y1) = next((pair for pair in zip(points, points[1:]) if x <= pair[1][0]),
                              (points[-2], points[-1]))
    drop_tenths = 10 * (y0 - y1) * (x - x0) // (x1 - x0)
    return (10 * y0 - drop_tenths + 5) // 10
