"""Offline decoding of EH-203 2.16 calculation replies. No serial I/O."""

from __future__ import annotations

_FIELDS = {
    "L1": dict(curve=0, night=4, autumn=6, high_limit=9, low_limit=10,
               return_effect=11, shift=13, target=14),
    "L2": dict(curve=15, night=19, autumn=21, high_limit=23, low_limit=24,
               shift=25, target=26),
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

    Differences can reflect a pending update, standby or an unmodelled term.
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
