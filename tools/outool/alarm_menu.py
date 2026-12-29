"""Read-only decoding of complete Ouflex alarm menu replies."""
import struct
from typing import NamedTuple

from .rpc import XDR, words


class AlarmRow(NamedTuple):
    row: int
    object_id: int
    label: str
    fields: tuple[str, ...]


def _alarm_column(data, dtype):
    # The observed "no rows" response is different for each type.
    empty = words(2, 1, 30) + bytes(20) if dtype == 30 else words(2, 1, 10)
    if data == empty:
        return []
    stream = XDR(data)
    if stream.uint() != 1:
        raise ValueError("Unavailable alarm column")
    result = []
    while True:
        more = stream.uint()
        if more == 0:
            break
        if more != 1 or stream.uint() != dtype:
            raise ValueError("Unexpected alarm row type")
        if dtype == 30:
            _, obj, prop, _ = struct.unpack(">4I", stream.take(16))
            if obj not in range(38600704, 38600725) or prop != 75:
                raise ValueError("Unknown EK1 alarm reference")
            result.append(obj)
        else:
            buf, used = stream.blob(), stream.uint()
            if used > len(buf) or b"\0" in buf[:used]:
                raise ValueError("Invalid alarm text")
            # Discard unused buffer bytes. A standalone A3 separates fields.
            text = buf[:used].decode("utf-8", "surrogateescape")
            parts = tuple(text.split("\udca3"))
            for part in parts:
                part.encode("utf-8")  # Reject any other undecodable byte.
            result.append(parts)
    stream.done()
    if not result:
        raise ValueError("Unrecognized empty alarm column")
    return result


def alarm_rows(refs_before, labels, details, refs_after):
    """Decode complete RPC responses in acquisition order (211, 210, 566, 211).

    Check row alignment and keep duplicate alarms in source order. Matching
    references cannot detect an event replaced by another for the same object.
    """
    ids = _alarm_column(refs_before, 30)
    titles = _alarm_column(labels, 10)
    fields = _alarm_column(details, 10)
    if ids != _alarm_column(refs_after, 30) or len(ids) != len(titles) or len(ids) != len(fields):
        raise ValueError("Alarm list changed or columns have different lengths")
    return [AlarmRow(i, obj, titles[i][0], fields[i]) for i, obj in enumerate(ids)]
