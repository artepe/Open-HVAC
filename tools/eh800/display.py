"""Build the offline EH-800B display editor from local, unpadded USB exports."""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import struct

from tools.service_pro.service import ouman_image
from .formats import smallfont
from .views import write_views

PANELS = {
    "start.bmp": (240, 64), "L1_bg.bmp": (80, 48), "curve_bg.bmp": (65, 54),
    "set_bg.bmp": (100, 48), "alarm_bg.bmp": (80, 48), "sch_bg.bmp": (80, 48),
    "ea_bg.bmp": (62, 48), "rele_bg.bmp": (92, 58),
}
ICONS = ("alertsb", "curve", "curve2", "ea", "ea2", "l1b", "l2b", "rele", "schedule", "settings")
IMAGES = {**PANELS, **{name + ".bmp": (16, 16) for name in ICONS}}
LANGUAGES = ("english", "svenska", "eesti", "polish", "russian")


def display_image(name: str, data: bytes) -> dict:
    """Refuse a different header, mismatched panel or non-canonical stored length."""
    info, pixels = ouman_image.decode(data)
    w, h = IMAGES[name]
    if (info["format"] != "B2" or (info["width"], info["height"]) != (w, h)
            or info["offset"] != 54 or len(data) != 54 + h * ((w + 3) // 4)
            or ouman_image.encode_like(data, pixels) != data):
        raise ValueError(f"Unexpected B2 layout or padding for {name}")
    return {"name": name, "w": w, "h": h, "raw": base64.b64encode(data).decode("ascii")}


def languages(folder: Path) -> dict:
    """Keep ambiguous rows separate. Never guess a missing ID or separator."""
    table, issues, included = {}, [], []
    for lang in LANGUAGES:
        path = folder / (lang + ".lng")
        if not path.exists():
            continue
        included.append(lang)
        for line_no, row in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
            m = re.fullmatch(r"([0-9]{1,5})\|(.*)", row)
            if not m:
                issues.append([lang, line_no, "syntax", row])
                continue
            values = table.setdefault(int(m[1]), {}).setdefault(lang, [])
            if values:
                issues.append([lang, line_no, "duplicate", row])
            values.append(m[2])
    return {"languages": included, "table": table, "issues": issues}


def font_map(data: bytes) -> dict:
    glyphs, tail = smallfont(data)
    flags = {}
    for i, char in enumerate(glyphs):
        offset, = struct.unpack_from("<H", data, 11 + i * 4)
        flags[char] = struct.unpack_from("<HH", data, offset + 2)
    return {"glyphs": glyphs, "flags": flags, "tail_size": len(tail),
            "tail_repeated": bool(tail and data[:-len(tail)].endswith(tail))}


def build_display(folder: Path, out: Path) -> dict:
    images = [display_image(n, (folder / n).read_bytes()) for n in IMAGES if (folder / n).is_file()]
    if not images:
        raise ValueError("No matching B2 files found")
    dataset = {"images": images, **languages(folder)}
    font = folder / "smallfont.ehf"
    if font.is_file():
        dataset.update(font_map(font.read_bytes()))
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    write_views("display.html", out, "Nayttoeditori.html", "Display.html", dataset)
    return {"images": len(images), "glyphs": len(dataset.get("glyphs", {})),
            "languages": dataset["languages"], "text_ids": len(dataset["table"]),
            "irregular_rows": len(dataset["issues"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="Local folder with unpadded B2 images, optional EHFT and languages")
    parser.add_argument("--out", required=True, type=Path, help="New directory for the standalone HTML editor")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build_display(args.source, args.out), indent=2))
    except (ValueError, OSError) as exc:
        raise SystemExit(f"EH-800B: {exc}") from exc


if __name__ == "__main__":
    main()
