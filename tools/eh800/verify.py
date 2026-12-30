"""Verify the observed EH-800B 3.1.3 USB file set offline. Do not output rebuilt files."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import struct

from tools.service_pro.service import ouman_image
from .display import IMAGES, LANGUAGES, display_image, font_map
from .formats import CHANNELS, EPOCH, HEADER, SAMPLE, compare_otr, pack_week, records, trend, unpack_week

CRLF = b"\r\n"


def settings(binary, ini):
    """Use INI numbers and DAT tags. Never decode, display or guess private text."""
    rows = records(binary, ini)
    stored = bytearray(b"\x03\0")
    lines = [b"//objects.ini"]
    original = ini.split(CRLF)
    text_count = 0
    for row in rows:
        stored.extend(struct.pack("<HH", row.pid, row.tag))
        lines.append(f"[{row.name}]//{row.pid}".encode("ascii"))
        if row.value is None:
            text_count += 1
            stored.extend(binary[row.offset+4:row.offset+70])
            lines.append(original[len(lines)])
            continue
        numbers = (row.value, row.low, row.high)
        stored.extend(struct.pack("<HHH", *(v & 65535 for v in numbers)))
        for key, value in zip(("value", "min_value", "max_value"), numbers):
            lines.append(f"{key}={value}".encode("ascii"))
    if (len(rows), text_count) != (277, 7):
        raise ValueError("Unexpected settings profile")
    return bytes(stored), CRLF.join(lines) + CRLF


def encode_font(blob):
    font = font_map(blob)
    glyphs = font["glyphs"]
    head = bytearray(b"EHFT\x01\x09\x0b" + struct.pack("<H", len(glyphs)))
    position = len(head) + 4 * len(glyphs)
    body = bytearray()
    for c, rows in glyphs.items():
        head.extend(struct.pack("<HH", ord(c), position + len(body)))
        body.extend(struct.pack("<BBHH", len(rows[0]), len(rows), *font["flags"][c]))
        bits = "".join(rows)
        bits += "0" * (-len(bits) % 8)
        body.extend(int(bits, 2).to_bytes(len(bits) // 8, "big"))
    if font["tail_size"]:
        if not font["tail_repeated"] or len(body) < font["tail_size"]:
            raise ValueError("Unexpected EHFT trailer")
        body.extend(body[-font["tail_size"]:])
    return bytes(head + body)


def encode_ring(blob):
    samples = trend(blob)
    head, count, *_ = HEADER.unpack_from(blob)
    if len(samples) != count:
        raise ValueError("This round-trip check requires a full ring")
    data = bytearray(HEADER.pack(head, count, SAMPLE.size, *CHANNELS))
    for k in range(count):
        stamp, values = samples[(k-head) % count]
        data.extend(SAMPLE.pack(int((stamp - EPOCH).total_seconds()), *values))
    return bytes(data)


def encode_csv(blob):
    lines = blob.decode("utf-8").splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        day, stamp, *fields = line.removesuffix(";").split(";")
        when = datetime.strptime(day + " " + stamp, "%Y-%m-%d %H:%M:%S")
        tokens = [when.strftime("%Y-%m-%d;%H:%M:%S")]
        for text in fields:
            if not re.fullmatch(r"-?\d+,\d", text):
                raise ValueError("Expected a decimal comma and a single digit")
            scaled = int(text.replace(",", ""))
            whole, fraction = divmod(abs(scaled), 10)
            tokens.append(("-" if scaled < 0 else "") + f"{whole},{fraction}")
        out.append(";".join(tokens) + ";")
    return ("\r\n".join(out) + "\r\n").encode("utf-8")


def translations(blob, custom=False):
    """Keep row order, repeated IDs and malformed language lines intact."""
    payload = blob.rstrip(b"\x1a") if custom else blob
    text = payload.decode("utf-8" if custom else "utf-8-sig")
    out = []
    skipped = 0
    for row in text.splitlines():
        match = re.fullmatch(r"([0-9]+)\|(.*)", row)
        if match:
            out.append(str(int(match[1])) + "|" + match[2])
        else:
            skipped += 1
            out.append(row)
    data = ("\r\n".join(out) + "\r\n").encode("utf-8" if custom else "utf-8-sig")
    return data + b"\x1a" * (len(blob)-len(payload)), skipped


def check_folder(folder):
    """Read only fixed filenames. Return digests and structural statistics."""
    details = []

    def read(name):
        return (folder / name).read_bytes()

    def compare(name, original, rebuilt, note):
        if original != rebuilt:
            raise ValueError(f"{name} did not match after encoding")
        details.append(dict(name=name, bytes=len(original), sha256=hashlib.sha256(original).hexdigest(),
                            method=note, match=True))

    binary, ini = read("objects.dat"), read("objects.ini")
    stored, lines = settings(binary, ini)
    compare("objects.dat", binary, stored, "numeric records from INI, opaque text payloads and original tags")
    compare("objects.ini", ini, lines, "numeric sections and metadata, private value lines retained")
    for name in IMAGES:
        blob = read(name)
        display_image(name, blob)
        compare(name, blob, ouman_image.encode_like(blob, ouman_image.decode(blob)[1]), "B2 pixels, original header")
    font = read("smallfont.ehf")
    compare("smallfont.ehf", font, encode_font(font), "glyphs, index, flags, repeated tail")
    for name in [language + ".lng" for language in LANGUAGES] + ["suomi.edt"]:
        blob = read(name)
        result, odd = translations(blob, custom=name.endswith(".edt"))
        compare(name, blob, result, f"ordered text rows, {odd} unparsed lines retained, padding retained")
    weekly = read("L1_week.tpg")
    compare("L1_week.tpg", weekly, pack_week(unpack_week(weekly)), "raw weekly events")
    compare("L1_cndr.tpg", read("L1_cndr.tpg"), b"\xff" + bytes(399), "empty calendar only")
    ring, csv = read("trend.log"), read("trend.otr")
    matched = compare_otr(trend(ring), csv)
    compare("trend.log", ring, encode_ring(ring), "ring index, channel IDs, timestamps and signed values")
    compare("trend.otr", csv, encode_csv(csv), "local date, time and fixed-point numbers, header retained")
    service = read("Service.ini")
    if service not in (b"[Service]\r\nkeylog=0\r\n", b"[Service]\r\nkeylog=1\r\n"):
        raise ValueError("Unrecognised service configuration")
    keylog = int(service.split(b"=")[1].strip())
    compare("Service.ini", service, f"[Service]\r\nkeylog={keylog}\r\n".encode(), "stored keylog flag")
    log = read("error.log")
    rebuilt = bytearray()
    for line in log.decode("ascii").splitlines():
        stamp, code = line.split()
        date = datetime.strptime(stamp, "%Y%m%d%H%M")
        rebuilt.extend(f"{date:%Y%m%d%H%M} {int(code):03d}\r\n".encode())
    compare("error.log", log, bytes(rebuilt), "date, time and event number")
    return {"matching_files": len(details), "bytes": sum(row["bytes"] for row in details),
            "common_trend_samples": matched, "files": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, help="Local copy of the 33 stored files without transfer padding")
    args = parser.parse_args()
    try:
        print(json.dumps(check_folder(args.folder), indent=2))
    except (ValueError, OSError, IndexError, struct.error) as exc:
        # A failed parser may have seen a private field. Never echo exceptions containing its contents.
        raise SystemExit("EH-800B: incomplete, inconsistent or unsupported local export") from exc


if __name__ == "__main__":
    main()
