"""The restore exercise operates on simulated memory only."""
from unittest.mock import patch

import pytest

from tools.eh203_restore_demo import Simulator
from tools.eh203_trial import RestoreConflict, trial


def test_restores_only_changed_field_without_serial():
    with patch("serial.Serial", side_effect=AssertionError):
        sim = Simulator()
        baseline = sim.blocks.copy()
        result = sim.experiment()
    writes = [bytes.fromhex(f["tx"]) for f in sim.frames if f["tx"].startswith("02 82")]
    assert len(writes) == 2 and result["verified_bytes"] == 31 and result["restored"]
    assert [i for i in range(31) if writes[0][5 + i] != writes[1][5 + i]] == [2]
    assert sim.blocks == baseline


def test_lost_ack_restores_without_retry():
    sim = Simulator()
    before = sim.blocks.copy()
    exchange = sim.exchange

    def lose_ack(tx):
        rx = exchange(tx)
        if tx[1] == 0x82 and sim.blocks[13] != before[13]:
            raise TimeoutError("lost ack")
        return rx

    with patch.object(sim, "exchange", side_effect=lose_ack):
        assert sim.experiment()["acknowledgements"] == [False, True]
    assert sim.blocks == before
    assert sum(f["tx"].startswith("02 82") for f in sim.frames) == 2


@pytest.mark.parametrize("changed", [1, 13])
def test_restore_never_clobbers_a_concurrent_change(changed):
    sim = Simulator()
    exchange = sim.exchange

    def interfere(tx):
        rx = exchange(tx)
        if tx[1] == 0x82:
            sim.blocks[changed] = b"\x09" + sim.blocks[changed][1:]
        return rx

    with patch.object(sim, "exchange", side_effect=interfere), pytest.raises(RestoreConflict):
        sim.experiment()
    assert sum(f["tx"].startswith("02 82") for f in sim.frames) == 1
    assert sim.blocks[changed][0] == 9


def test_wrong_prior_value_is_rejected():
    sim = Simulator()
    sim.blocks[13] = bytes(31)
    with pytest.raises(RestoreConflict):
        sim.experiment()
    assert all(f["tx"].startswith("02 81") for f in sim.frames)


def test_mismatched_captures_never_send():
    sim = Simulator()
    with pytest.raises(ValueError):
        trial(sim.exchange, sim.reference, {**sim.reference, 13: bytes(31)})
    assert sim.frames == []


def test_trial_and_restore_are_byte_exact():
    sim = Simulator()
    result = sim.experiment()
    frames = [bytes.fromhex(f["tx"]) for f in sim.frames if f["tx"].startswith("02 82")]
    assert result["acknowledgements"] == [True, True] and result["trial_readback"]
    assert [(f[6:8].hex(), f[-1]) for f in frames] == [("00e1", 0x10), ("00d7", 6)]
    assert frames[1][5:-1] == sim.reference[13]


def test_failed_restore_is_reported_without_retry():
    sim = Simulator()
    exchange = sim.exchange

    def ignore_restore(tx):
        if tx[1] == 0x82 and tx[5:-1] == sim.reference[13]:
            return bytes.fromhex("02 02 02 00 0d 11")
        return exchange(tx)

    with pytest.raises(RestoreConflict, match="not restored"):
        trial(ignore_restore, sim.reference, sim.reference)
