"""Display images of Ouman controllers, decoded and re-encoded without changing their header.

Formats:
  B2  EH-800 / EH-800B. The 54-byte Windows bitmap header with "B2" instead of "BM", no
      palette, 2 bits per pixel (0 white ... 3 black), the first pixel in the lowest two bits,
      rows padded to whole bytes, top row first.
  BM  Ouflex C family (C203, S203, Ouflex M): ordinary Windows bitmaps, 1, 4 or 8 bits per
      pixel with a palette (start.bmp is 132 x 64 at 4 bits), bottom row first.

encode_like() writes new pixels into a copy of the original file: the header, palette, file
length and any trailing bytes stay byte for byte the same, so the controller sees a file of
the same type and size. Pixels arrive as 8-bit grey (0 black ... 255 white), width x height.
"""
from __future__ import annotations

import struct
import zlib


class ImageError(ValueError):
    pass


def _u16(d, o):
    return struct.unpack_from("<H", d, o)[0]


def _u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def _i32(d, o):
    return struct.unpack_from("<i", d, o)[0]


def info(data):
    if len(data) < 54 or data[:2] not in (b"B2", b"BM"):
        raise ImageError("The file is not an Ouman display image")
    kind = data[:2].decode()
    offset, header = _u32(data, 10), _u32(data, 14)
    width, height = _i32(data, 18), _i32(data, 22)
    bpp, compression = _u16(data, 28), _u32(data, 30)
    if not (0 < width <= 1024 and 0 < abs(height) <= 1024):
        raise ImageError("The image size is not valid")
    if compression:
        raise ImageError("Compressed images are not supported")
    out = dict(format=kind, width=width, height=abs(height), bpp=bpp, offset=offset)
    if kind == "B2":
        if bpp != 2:
            raise ImageError("A B2 image should be 2-bit")
        out.update(stride=(width * 2 + 7) // 8, top_down=True, palette=[255, 170, 85, 0])
    else:
        if bpp not in (1, 4, 8):
            raise ImageError("1-, 4- and 8-bit BMP images are supported")
        colors = _u32(data, 46) or (1 << bpp)
        start = 14 + header
        palette = []
        for i in range(colors):
            b, g, r = data[start + 4 * i:start + 4 * i + 3]
            palette.append(round(0.299 * r + 0.587 * g + 0.114 * b))
        out.update(stride=((width * bpp + 31) // 32) * 4, top_down=height < 0, palette=palette)
    end = out["offset"] + out["stride"] * out["height"]
    if out["offset"] < 54 or end > len(data):
        raise ImageError("The image file is incomplete")
    levels = sorted(set(out["palette"]), reverse=True)
    if kind == "BM" and bpp >= 4 and 0 in levels and 255 in levels:
        # Ouman's 4-bit start images carry the 16-colour VGA palette but the displays are
        # monochrome: the vendor images use only black (0) and white (15).
        levels = [255, 0]
    out["levels"] = levels
    return out


def decode(data):
    """-> (info, grey bytes width*height, 0 = black, 255 = white)."""
    i = info(data)
    w, h, stride, bpp = i["width"], i["height"], i["stride"], i["bpp"]
    grey = bytearray(w * h)
    pal = i["palette"]
    for y in range(h):
        row = i["offset"] + stride * (y if i["top_down"] else h - 1 - y)
        for x in range(w):
            if i["format"] == "B2":
                v = (data[row + x // 4] >> ((x % 4) * 2)) & 3
            else:
                bit = x * bpp
                v = (data[row + bit // 8] >> (8 - bpp - bit % 8)) & ((1 << bpp) - 1)
            grey[y * w + x] = pal[v] if v < len(pal) else 0
    return i, bytes(grey)


def _nearest(pal, g, used):
    best, err = 0, 999
    for idx in used:
        e = abs(pal[idx] - g)
        if e < err:
            best, err = idx, e
    return best


def encode_like(original, grey):
    """Replace the pixels of `original` (same width and height) with `grey`."""
    i = info(original)
    w, h, stride, bpp = i["width"], i["height"], i["stride"], i["bpp"]
    if len(grey) != w * h:
        raise ImageError("The new image must be %d × %d" % (w, h))
    out = bytearray(original)
    pal = i["palette"]
    # use one palette index per distinct grey so equal greys keep their original index
    used, seen = [], set()
    for idx, g in enumerate(pal):
        if g not in seen:
            seen.add(g)
            used.append(idx)
    for y in range(h):
        row = i["offset"] + stride * (y if i["top_down"] else h - 1 - y)
        out[row:row + stride] = bytes(stride)
        for x in range(w):
            v = _nearest(pal, grey[y * w + x], used)
            if i["format"] == "B2":
                out[row + x // 4] |= v << ((x % 4) * 2)
            else:
                bit = x * bpp
                out[row + bit // 8] |= v << (8 - bpp - bit % 8)
    return bytes(out)


def png(width, height, grey):
    """8-bit greyscale PNG for the browser preview."""
    raw = b"".join(b"\0" + grey[y * width:(y + 1) * width] for y in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def same_pixels(a, b):
    """True when two image files carry the same header and pixel area."""
    ia, ib = info(a), info(b)
    end = ia["offset"] + ia["stride"] * ia["height"]
    return ia == ib and a[:end] == b[:end]
