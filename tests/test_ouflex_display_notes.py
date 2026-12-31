"""Offline Ouflex LCD fixtures. All pixels are synthetic. No firmware or device access."""

import hashlib
import json
from pathlib import Path

import pytest


NOTES = Path(__file__).resolve().parents[1] / "docs/ouman/ouflex/research"
DATA = json.loads((NOTES / "display-2026-12-31.json").read_text(encoding="utf-8"))
LCD = DATA["lcd_model"]
PATTERNS = DATA["synthetic_position_patterns"]


def test_controller_menu_and_display_measurements_have_separate_scope():
    live = DATA["hardware"]
    assert live["matched_menu_label_format_pairs"] == 9
    assert live["display_version_verified_on_date"] is False
    assert live["display_firmware_read_back"] is False
    assert live["physical_game_demonstrated"] is False
    assert live["writes_during_checks"] is False
    assert DATA["application_archive"]["row_types"] == [3, 2, 2, 2]
    menu = DATA["menu_emulation"]
    assert menu["full_screen_names"] == ["splash"]
    x, y = menu["draw_origin"]
    assert (LCD["width"] - x, LCD["height"] - y) == (236, 48)
    assert {s["source"] for s in menu["samples"]} == {"vendor", "earlier custom start image"}
    for sample in menu["samples"]:
        assert sample["states"] == 7
        assert sample["distinct_menu_frames"] > sample["distinct_icon_bitmaps"] == 1


def test_logical_transfers_and_frame_sizes():
    pixels = LCD["width"] * LCD["height"]
    assert pixels == LCD["pixel_positions_checked"] == 15360
    assert pixels * LCD["bits_per_pixel"] == LCD["frame_bytes"] * 8
    assert LCD["height"] * LCD["row_bytes"] == LCD["frame_bytes"] == 3840
    assert LCD["data_groups"] * LCD["data_bytes_per_group"] == LCD["selected_falling"]["bytes"] == 7680
    assert LCD["selected_rising"]["bytes"] == 5120
    assert LCD["selected_falling"]["commands"] == LCD["selected_rising"]["commands"] == 4
    assert LCD["signal_timing_measured"] is False
    game = DATA["game_emulation"]
    assert game["changes_per_reference"] * game["references"] == game["total_changes_compared"]
    assert game["differences_after_fix"] == 0
    assert [p["shift"] for p in PATTERNS] == list(range(0, pixels.bit_length(), 2))


@pytest.mark.parametrize("pattern", PATTERNS, ids=lambda p: f"shift-{p['shift']}")
def test_every_pixel_position_against_recorded_display_output(pattern):
    """Seven pairs of index bits give each pixel a unique sequence of shades."""
    width, height = LCD["width"], LCD["height"]
    pixels = bytes((n >> pattern["shift"]) & 3 for n in range(width * height))
    packed = bytes(a | b << 2 | c << 4 | d << 6 for a, b, c, d in zip(*[iter(pixels)] * 4, strict=True))
    assert hashlib.sha256(packed).hexdigest() == pattern["packed_sha256"]

    # Reverse the order of three-pixel groups within each row, keeping lanes in order.
    wire = bytearray()
    for start in range(0, len(pixels), width):
        row = pixels[start:start + width]
        lanes = b"".join(row[x:x + 3] for x in range(width - 3, -1, -3))
        wire.extend((a << 6) | (b << 2) for a, b in zip(lanes[::2], lanes[1::2], strict=True))
    assert len(wire) == LCD["selected_falling"]["bytes"]
    assert hashlib.sha256(wire).hexdigest() == pattern["lcd_sha256"]
