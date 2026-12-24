"""Minimal readers for Ouflex Tool project data on the controller.

* read_7z(data): single-folder 7z archives with an unencoded header and an LZMA or LZMA2
  coder, as written by Ouflex Tool into /root/tool_data.zip.  Standard library only.
* load(data): .NET BinaryFormatter stream (MS-NRBF) -> Python objects.  Classes become
  NObj (dict with .cls), arrays become lists, references are resolved.

Read only.  Nothing here executes or instantiates serialized types.
"""
import lzma
import struct


# ---------------------------------------------------------------- 7z ----
class _B:
    def __init__(self, d, p=0):
        self.d, self.p = d, p

    def byte(self):
        b = self.d[self.p]
        self.p += 1
        return b

    def num(self):
        first = self.byte()
        mask, extra = 0x80, 0
        while extra < 8 and first & mask:
            extra += 1
            mask >>= 1
        value = int.from_bytes(self.d[self.p:self.p + extra], "little")
        self.p += extra
        if extra < 8:
            value |= (first & (mask - 1)) << (8 * extra)
        return value

    def take(self, n):
        v = self.d[self.p:self.p + n]
        self.p += n
        return v


def read_7z(data):
    if data[:6] != b"7z\xbc\xaf\x27\x1c":
        raise ValueError("not a 7z archive")
    off, size, _ = struct.unpack_from("<QQI", data, 12)
    b = _B(data[32 + off:32 + off + size])
    if b.byte() != 0x01:
        raise ValueError("compressed 7z headers are not supported")
    pack_pos = pack_size = coder = props = unpack = None
    names = []
    while True:
        t = b.byte()
        if t == 0x00:
            break
        if t == 0x04:  # MainStreamsInfo
            while True:
                s = b.byte()
                if s == 0x00:
                    break
                if s == 0x06:  # PackInfo
                    pack_pos, n = b.num(), b.num()
                    if n != 1:
                        raise ValueError("more than one packed stream")
                    while True:
                        k = b.byte()
                        if k == 0x00:
                            break
                        if k == 0x09:
                            pack_size = b.num()
                        elif k == 0x0A:
                            b.take(4 + 1)
                elif s == 0x07:  # UnpackInfo
                    assert b.byte() == 0x0B and b.num() == 1 and b.byte() == 0
                    if b.num() != 1:
                        raise ValueError("more than one coder")
                    flags = b.byte()
                    coder = b.take(flags & 0x0F)
                    props = b.take(b.num()) if flags & 0x20 else b""
                    assert b.byte() == 0x0C
                    unpack = b.num()
                    k = b.byte()
                    if k == 0x0A:
                        if b.byte():
                            b.take(4)
                        k = b.byte()
                    assert k == 0x00
                elif s == 0x08:  # SubStreamsInfo (one stream: optional CRC only)
                    k = b.byte()
                    if k == 0x0A:
                        if b.byte():
                            b.take(4)
                        k = b.byte()
                    if k != 0x00:
                        raise ValueError("7z: more than one substream")
        elif t == 0x05:  # FilesInfo
            n = b.num()
            while True:
                k = b.byte()
                if k == 0x00:
                    break
                sz = b.num()
                chunk = b.take(sz)
                if k == 0x11:
                    names = chunk[1:].decode("utf-16le").split("\0")[:n]
        else:
            raise ValueError(f"unknown 7z property ID {t}")
    raw = data[32 + pack_pos:32 + pack_pos + pack_size]
    if coder == b"\x21":
        p = props[0]
        dict_size = (2 | (p & 1)) << (p // 2 + 11)
        filt = [{"id": lzma.FILTER_LZMA2, "dict_size": dict_size}]
    elif coder == b"\x03\x01\x01":
        d = props[0]
        filt = [{"id": lzma.FILTER_LZMA1, "lc": d % 9, "lp": (d // 9) % 5, "pb": d // 45,
                 "dict_size": int.from_bytes(props[1:5], "little")}]
    else:
        raise ValueError("unknown 7z coder " + coder.hex())
    out = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filt).decompress(raw, unpack)
    if len(out) != unpack or len(names) != 1:
        raise ValueError("expected exactly one file")
    return {names[0]: out}


# -------------------------------------------------------------- NRBF ----
class NObj(dict):
    __slots__ = ("cls", "oid")

    def __repr__(self):
        return f"<{self.cls} {len(self)} fields>"


class Ref:
    __slots__ = ("id",)

    def __init__(self, i):
        self.id = i


PRIM = {
    1: ("<?", 1), 2: ("<B", 1), 3: None, 5: None, 6: ("<d", 8), 7: ("<h", 2), 8: ("<i", 4),
    9: ("<q", 8), 10: ("<b", 1), 11: ("<f", 4), 12: ("<q", 8), 13: ("<q", 8), 14: ("<H", 2),
    15: ("<I", 4), 16: ("<Q", 8), 18: None,
}


class _R:
    def __init__(self, d):
        self.d, self.p = d, 0
        self.objs, self.meta = {}, {}

    def u8(self):
        v = self.d[self.p]
        self.p += 1
        return v

    def i32(self):
        v = struct.unpack_from("<i", self.d, self.p)[0]
        self.p += 4
        return v

    def string(self):
        n, shift = 0, 0
        while True:
            b = self.u8()
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        s = self.d[self.p:self.p + n].decode("utf-8", "replace")
        self.p += n
        return s

    def prim(self, t):
        if t == 3:  # char (utf-8, 1..4 bytes)
            b = self.d[self.p]
            n = 1 if b < 0x80 else 2 if b < 0xE0 else 3 if b < 0xF0 else 4
            v = self.d[self.p:self.p + n].decode("utf-8", "replace")
            self.p += n
            return v
        if t in (5, 18):  # decimal / string
            return self.string()
        if t == 17:
            return None
        fmt, n = PRIM[t]
        v = struct.unpack_from(fmt, self.d, self.p)[0]
        self.p += n
        return v

    # member type info
    def addinfo(self, bt):
        if bt == 0 or bt == 7:
            return self.u8()
        if bt == 3:
            return self.string()
        if bt == 4:
            return (self.string(), self.i32())
        return None

    def classinfo(self):
        oid, name, n = self.i32(), self.string(), None
        n = self.i32()
        members = [self.string() for _ in range(n)]
        return oid, name, members

    def values(self, obj, members, types):
        for m, (bt, info) in zip(members, types):
            v = self.value(bt, info)
            if isinstance(v, _Nulls):
                v = None
            obj[m] = v

    def value(self, bt, info):
        if bt == 0:
            return self.prim(info)
        return self.record()

    def record(self):
        t = self.u8()
        if t == 0:
            self.p += 16
            return self.record()
        if t in (4, 5):  # class with members and types
            oid, name, members = self.classinfo()
            bts = [self.u8() for _ in members]
            infos = [self.addinfo(bt) for bt in bts]
            if t == 5:
                self.i32()
            types = list(zip(bts, infos))
            self.meta[oid] = (name, members, types)
            return self._obj(oid, name, members, types)
        if t == 1:  # ClassWithId
            oid, mid = self.i32(), self.i32()
            name, members, types = self.meta[mid]
            self.meta[oid] = self.meta[mid]
            return self._obj(oid, name, members, types)
        if t in (2, 3):
            raise ValueError("class without types not supported")
        if t == 6:
            oid, s = self.i32(), self.string()
            self.objs[oid] = s
            return s
        if t == 8:
            pt = self.u8()
            return self.prim(pt)
        if t == 9:
            return Ref(self.i32())
        if t == 10:
            return None
        if t == 12:
            self.i32()
            self.string()
            return self.record()
        if t == 13:
            return _Nulls(self.u8())
        if t == 14:
            return _Nulls(self.i32())
        if t == 15:
            oid, n, pt = self.i32(), self.i32(), self.u8()
            if pt == 2:
                arr = bytes(self.d[self.p:self.p + n])
                self.p += n
            else:
                arr = [self.prim(pt) for _ in range(n)]
            self.objs[oid] = arr
            return arr
        if t in (16, 17):
            oid, n = self.i32(), self.i32()
            arr = []
            self.objs[oid] = arr
            while len(arr) < n:
                v = self.record()
                if isinstance(v, _Nulls):
                    arr.extend([None] * v.n)
                else:
                    arr.append(v)
            return arr
        if t == 7:  # BinaryArray
            oid, kind, rank = self.i32(), self.u8(), self.i32()
            lengths = [self.i32() for _ in range(rank)]
            if kind in (3, 4, 5):
                [self.i32() for _ in range(rank)]
            bt = self.u8()
            info = self.addinfo(bt)
            total = 1
            for x in lengths:
                total *= x
            arr = []
            self.objs[oid] = arr
            while len(arr) < total:
                v = self.value(bt, info)
                if isinstance(v, _Nulls):
                    arr.extend([None] * v.n)
                else:
                    arr.append(v)
            return arr
        if t == 11:
            return _End()
        raise ValueError(f"NRBF record {t} at {self.p - 1}")

    def _obj(self, oid, name, members, types):
        o = NObj()
        o.cls, o.oid = name, oid
        self.objs[oid] = o
        self.values(o, members, types)
        return o


class _Nulls:
    def __init__(self, n):
        self.n = n


class _End:
    pass


def load(data):
    r = _R(data)
    if r.u8() != 0:
        raise ValueError("not a BinaryFormatter stream")
    root_id = r.i32()
    r.p = 17
    while True:
        v = r.record()
        if isinstance(v, _End):
            break
    seen = set()

    def fix(x):
        if isinstance(x, Ref):
            return r.objs.get(x.id)
        if isinstance(x, (NObj, list)) and id(x) not in seen:
            seen.add(id(x))
            items = x.items() if isinstance(x, NObj) else enumerate(x)
            for k, v in list(items):
                x[k] = fix(v)
        return x

    for o in list(r.objs.values()):
        fix(o)
    return r.objs[root_id], r.objs
