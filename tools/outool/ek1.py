"""Read-only decoders for the observed Ouflex EK1 1.1.2 layout."""
import struct
from typing import NamedTuple


class Alarm(NamedTuple):
    active: bool
    unacknowledged: bool
    priority: int
    group: int


class Message(NamedTuple):
    slot: int
    object_id: int
    text: str


def _word(value):
    if type(value) is not int or not 0 <= value <= 65535:
        raise ValueError("Expected an unsigned 16-bit register")


def alarm(word):
    """Use EK1 Ounet masks. Acknowledgement transitions remain unverified."""
    _word(word)
    return Alarm(bool(word & 1), bool(word & 2), (word >> 2) & 7, (word >> 5) & 15)


def alarm_delays(object_id, payload):
    """Entry and exit seconds from the 44-byte type 24 body of property 83."""
    if object_id not in range(38600714, 38600725) or len(payload) != 44:
        raise ValueError("Unsupported EK1 alarm object or length")
    tag1, tag2, entry, exit_delay = struct.unpack_from(">4I", payload)
    if (tag1, tag2) != (65, 65):
        raise ValueError("Unknown EK1 alarm layout")
    return entry, exit_delay


def calendar_changes(prop, registers):
    """Return zero-based record positions differing from the EK1 baseline."""
    if prop not in (604, 543, 588) or len(registers) != 120:
        raise ValueError("Expected 120 registers for property 604, 543 or 588")
    for value in registers:
        _word(value)
    baseline = (0, 0, 255, 0) if prop == 543 else (0, 0, 0, 65535)
    changes = []
    for i in range(30):
        expected = (127, 0, 0, 0) if prop == 588 and i == 0 else baseline
        if tuple(registers[4*i:4*i+4]) != expected:
            changes.append(i)
    return changes


def empty_exception_calendar(object_id, prop, reply, index=0xffffffff):
    """Recognize only the complete observed RPC reply, including its header."""
    return (object_id in range(72155136, 72155148) and prop == 543
            and index == 0xffffffff and reply == struct.pack(">3I", 2, 1, 20) + bytes(84))


def messages(data):
    """Decode local EK1 msgdata.dat in slot order, preserving repeated alarms."""
    if len(data) % 272:
        raise ValueError("Incomplete EK1 message slot")
    result = []
    for offset in range(0, len(data), 272):
        record = data[offset:offset+272]
        if not any(record):
            continue
        obj, = struct.unpack_from("<I", record, 8)
        text, terminator, _ = record[25:].partition(b"\0")
        if obj not in range(38600704, 38600725) or not terminator:
            raise ValueError("Unknown EK1 message layout")
        result.append(Message(offset // 272, obj, text.decode("utf-8")))
    return result
