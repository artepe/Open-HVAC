"""Offline observations for EH-203. No serial client, requests or acknowledgements."""
from __future__ import annotations

from dataclasses import dataclass

from .profile import BAD_SENSOR_WORD, controller_time
from .protocol import ProtocolError, read_response

# Manual measurement number -> Trend nvIndex. Routing is installation dependent.
MEASUREMENTS = (18, 20, 21, 23, 26, 27, 24, 25, 33, 34, 41)


def message_hint(status: int) -> bool:
    """Trend ConnectionServer predicate on a validated successful response."""
    if type(status) is not int or not 0 <= status <= 255 or status & 0x81:
        raise ProtocolError("Expected successful reply status")
    return status & 0x38 == 0x20


@dataclass(frozen=True)
class Word:
    offset: int
    signed: int
    tenths: float | None
    hundredths: float | None
    marker: bool


@dataclass(frozen=True)
class Record:
    status: int
    message_hint: bool
    clock_bytes: bytes
    clock_candidate: str | None
    index_candidates: tuple[tuple[int, int], ...]
    word_candidates: tuple[Word, ...]


def record46(frame: bytes) -> Record:
    """Interpret one previously recorded frame. No candidate identifies an alarm."""
    if len(frame) != 35:
        raise ProtocolError("Expected 29 bytes of ID 46 data")
    status = frame[1]
    hint = message_hint(status)
    data = read_response(frame, 46, alternate_status=status)
    clock = data[16:23]
    try:
        candidate = controller_time(clock)
    except ProtocolError:
        candidate = None
    indices = []
    words = []
    # Search all alignments outside the clock hypothesis. Keep zero as a value.
    for start, stop in ((0, 16), (23, 29)):
        for i in range(start, stop):
            if 1 <= data[i] <= len(MEASUREMENTS):
                indices.append((i, data[i]))
            if i + 1 == stop:
                continue
            pair = data[i:i+2]
            marker = int.from_bytes(pair, "big") == BAD_SENSOR_WORD
            raw = int.from_bytes(pair, "big", signed=True)
            words.append(Word(i, raw, None if marker else raw / 10,
                              None if marker else raw / 100, marker))
    return Record(status, hint, clock, candidate, tuple(indices), tuple(words))
