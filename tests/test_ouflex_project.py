"""Offline tests for the 7z / BinaryFormatter project reader, with synthetic data only."""
import json
import lzma
import struct
import unittest

from tools.outool import nrbf, project


def s7(text):
    raw = text.encode()
    n, out = len(raw), bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out) + raw


class Writer:
    """Tiny MS-NRBF encoder covering the records the reader needs."""

    def __init__(self):
        self.out = bytearray(b"\x00" + struct.pack("<iiii", 1, -1, 1, 0) + b"\x0c" + struct.pack("<i", 2) + s7("Lib"))
        self.next = 2

    def oid(self):
        self.next += 1
        return self.next

    def obj(self, cls, **fields):
        oid = self.oid()
        names = list(fields)
        rec = bytearray(b"\x05" + struct.pack("<i", oid) + s7(cls) + struct.pack("<i", len(names)))
        for n in names:
            rec += s7(n)
        kinds = []
        for n in names:
            v = fields[n]
            kinds.append(0 if isinstance(v, int) and not isinstance(v, bool) else 1 if isinstance(v, str) else 2)
        rec += bytes(kinds)
        rec += bytes(8 for k in kinds if k == 0)
        rec += struct.pack("<i", 2)
        for n, k in zip(names, kinds):
            v = fields[n]
            if k == 0:
                rec += struct.pack("<i", v)
            elif k == 1:
                rec += b"\x06" + struct.pack("<i", self.oid()) + s7(v)
            elif v is None:
                rec += b"\x0a"
            elif isinstance(v, Ref):
                rec += b"\x09" + struct.pack("<i", v.id)
            else:
                rec += v
        return oid, bytes(rec)

    def array(self, items):
        rec = bytearray(b"\x10" + struct.pack("<ii", self.oid(), len(items)))
        for x in items:
            rec += x
        return bytes(rec)


class Ref:
    def __init__(self, i):
        self.id = i


def num7z(n):
    k = 0
    while n >= 1 << (8 * k + 7 - k):
        k += 1
    first = ((0xFF00 >> k) & 0xFF) | (n >> (8 * k))
    return bytes([first]) + (n & ((1 << (8 * k)) - 1)).to_bytes(k, "little")


def make_7z(name, data):
    packed = lzma.compress(data, format=lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 1 << 20}])
    fname = b"\x00" + (name + "\0").encode("utf-16le")
    header = (b"\x01\x04\x06" + num7z(0) + num7z(1) + b"\x09" + num7z(len(packed)) + b"\x00"
              b"\x07\x0b" + num7z(1) + b"\x00" + num7z(1) + b"\x21\x21\x01\x10\x0c" + num7z(len(data)) + b"\x00"
              b"\x00\x05" + num7z(1) + b"\x11" + num7z(len(fname)) + fname + b"\x00\x00")
    start = struct.pack("<QQI", len(packed), len(header), 0)
    return b"7z\xbc\xaf\x27\x1c\x00\x04" + struct.pack("<I", 0) + start + packed + header


def sample_project():
    w = Writer()
    out_id, out_pin = w.obj("X.CBacnetSoftpointObject", m_VariableName="Out", m_ObjectIdentifier=5)
    _, in_pin = w.obj("X.CBacnetSoftpointObject", m_VariableName="In", m_ObjectIdentifier=6,
                      m_ReferenceObject=Ref(out_id))
    _, prim = w.obj("X.CPrimitiveData", m_TypeName="Or", m_LibraryName="Lib", m_ObjectList=w.array([in_pin]))
    _, blk = w.obj("X.CRuntimeComponent", m_VariableName="Blk", m_ExecutionOrder=2, m_XCordinate=10,
                   m_YCordinate=20, m_ComponentData=prim)
    _, app_data = w.obj("X.CApplicationData", m_ObjectList=w.array([out_pin]), **{"CBaseContainerData+m_RuntimeComponents": w.array([blk])})
    _, app = w.obj("X.CRuntimeComponent", m_VariableName="App", m_ExecutionOrder=1, m_XCordinate=0,
                   m_YCordinate=0, m_ComponentData=app_data)
    _, io = w.obj("X.COuFlexUnivInput", m_VariableName="UI 1", m_ChannelName="UI 1", m_ObjectIdentifier=851968)
    _, apps = w.obj("X.CApplicationCollection", m_RuntimeComponents=w.array([app]), m_ObjectList=w.array([io]))
    root = bytearray(b"\x05" + struct.pack("<i", 1) + s7("OuFlex.DeviceManager.OuFlexDevice.COuFlexDevice")
                     + struct.pack("<i", 3) + s7("m_Password") + s7("m_Applications") + s7("CDevice+m_Name")
                     + bytes([1, 2, 1]) + struct.pack("<i", 2)
                     + b"\x06" + struct.pack("<i", 900) + s7("not-for-output")
                     + apps
                     + b"\x06" + struct.pack("<i", 901) + s7("Bench"))
    return bytes(w.out + root + b"\x0b")


class ProjectReaderTests(unittest.TestCase):
    def test_7z_lzma2_roundtrip(self):
        data = b"device project " * 5000
        self.assertEqual(nrbf.read_7z(make_7z("device.dev", data)), {"device.dev": data})

    def test_rejects_non_7z(self):
        with self.assertRaises(ValueError):
            nrbf.read_7z(b"PK\x03\x04" + bytes(40))

    def test_model_links_and_secrets(self):
        blob = sample_project()
        for source in (blob, make_7z("device.dev", blob)):
            m = project.parse(source)
            self.assertEqual(m["device"]["name"], "Bench")
            self.assertEqual(m["counts"]["applications"], 1)
            self.assertEqual(m["counts"]["blocks"], 1)
            self.assertEqual(m["counts"]["links"], 1)
            self.assertEqual(m["counts"]["physical_points"], 1)
            blk = m["tree"][0]["children"][0]
            self.assertEqual((blk["id"], blk["type"], blk["x"], blk["y"]), ("App/Blk", "Or", 10, 20))
            self.assertEqual(blk["pins"][0]["ref"], {"node": "App", "pin": "Out", "obj": 5, "channel": None})
            self.assertNotIn("not-for-output", json.dumps(m))
            self.assertEqual(project.summary(m)["block_types"], {"Or": 1})

    def test_rejects_other_graph(self):
        w = Writer()
        _, o = w.obj("X.Other", a=1)
        blob = bytes(w.out[:1]) + struct.pack("<i", 3) + bytes(w.out[5:]) + o + b"\x0b"
        with self.assertRaises(ValueError):
            project.parse(blob)


if __name__ == "__main__":
    unittest.main()
