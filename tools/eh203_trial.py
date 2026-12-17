"""One reversible EH-203 2.18 bench trial. No serial entry point or HA service."""
from __future__ import annotations

from .eh203_capture import SETTINGS
from ouman_native.eh203 import response
from ouman_native.protocol import ProtocolError, checksum, read_request


class RestoreConflict(RuntimeError):
    """Stop when restoration cannot be safely confirmed."""


def prepare(first, second):
    """Require matching captures from the same instrument before any transmission."""
    for k in (1, *SETTINGS, 17):
        if len(first.get(k, b"")) != 31 or first[k] != second.get(k):
            raise ValueError(f"Missing or inconsistent reference block {k}")
    if first[1][4:18] != b"203\x00\xdaOct 29 12":
        raise ValueError("This trial is limited to the captured EH-203 2.18 build")
    before = first[13]
    # The only supported transition is +1.0 °C from this specific baseline.
    if before[1:3] != b"\x00\xd7":
        raise ValueError("Expected a 21.5 °C L1 room target")
    changed = before[:2] + b"\xe1" + before[3:]
    return before, changed


def _frame(block):
    body = bytes.fromhex("82 21 00 0d") + block
    return b"\x02" + body + bytes([checksum(body)])


def trial(exchange, first, second):
    """Exchange accepts one request and returns one complete response.

    Never resend a write. If the acknowledgement is lost, check live state.
    Only restore the exact trial block on the original device.
    """
    before, changed = prepare(first, second)
    ops = []

    def read(address):
        return response(exchange(read_request(address)), address)

    def verify_identity():
        if read(1) != first[1]:
            raise RestoreConflict("Controller identity differs")

    def send(block):
        try:
            ack = exchange(_frame(block))
        except (OSError, ProtocolError):
            return False
        return (len(ack) == 6 and ack[0] == 2 and ack[1] & 0x81 == 0
                and ack[2:5] == b"\x02\x00\x0d" and checksum(ack[1:-1]) == ack[-1])

    verify_identity()
    if read(13) != before or read(13) != before:
        raise RestoreConflict("Baseline changed before trial")
    verified = False
    try:
        ops.append(send(changed))
        verified = read(13) == changed
    finally:
        # A failed read or timeout never justifies a blind rollback. One
        # additional read-only state check is allowed if the line was noisy.
        for attempt in range(2):
            try:
                verify_identity()
                current = read(13)
                break
            except (OSError, ProtocolError) as err:
                if attempt:
                    raise RestoreConflict("Unable to confirm state, inspect the panel") from err
        if current == changed:
            ops.append(send(before))
        elif current != before:
            raise RestoreConflict("Concurrent change, automatic restore blocked")
        if read(13) != before:
            raise RestoreConflict("Original block not restored, inspect the panel")
        verify_identity()
        if read(13) != before:
            raise RestoreConflict("Second restoration check failed")
    return {"acknowledgements": ops, "trial_readback": verified,
            "restored": True, "verified_bytes": 31,
            "changed_offsets": [2] if verified else []}
