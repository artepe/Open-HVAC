"""Offline compatibility checks. No serial port or manufacturer files needed."""
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
import json
from types import SimpleNamespace
from tools.service_pro.c203 import c203_rtu as c
from tools.service_pro.c203.c203_map import blocks


def point(addr,kind="S32",n=2):
    return dict(address=addr, offset=addr-1, count=n, kind=kind, mask=0, enum="", decimals=1)


class FakeUSB:
    def __init__(self,lines):
        self.lines=iter(lines)
        self.sent=[]

    def write(self,data):
        self.sent.append(data)

    def read_until(self,*args,**kw):
        return next(self.lines)


class Protocol(unittest.TestCase):
    def test_request(self):
        self.assertEqual(c.request(1,0,1).hex(),"010300000001840a")
        self.assertEqual(c.request(10,200,6).hex(),"0a0300c80006454d")
        for bad in ((0,0,1),(248,0,1),(1,-1,1),(1,3,121),(1,65535,2),(True,0,1)):
            with self.assertRaises(ValueError):
                c.request(*bad)

    def test_synthetic_response(self):
        raw=bytes.fromhex("0a0304ffffff9c")
        raw+=c.crc(raw).to_bytes(2,"little")
        words=c.parse(raw,10,2)
        self.assertEqual(c.decode(point(201),words),(-10.0,""))
        with self.assertRaises(c.BadCRC):
            c.parse(raw[:-1]+bytes([raw[-1]^1]),10,2)
        for unit,count in [(11,2),(10,1)]:
            with self.assertRaises(IOError):
                c.parse(raw,unit,count)
        with self.assertRaises(c.DeviceException) as e:
            c.parse(bytes.fromhex("0A8313713F"),10,1)
        self.assertEqual(e.exception.code,19)

    def test_bridge(self):
        r=c.Reader(dict(port="test",bridge=True),10)
        tx=c.request(10,200,2)
        ack=b"TX 124 9600 8N1 "+tx.hex().encode()+b"\n"
        data=bytes.fromhex("0a0304000000fa")
        reply=data+c.crc(data).to_bytes(2,"little")
        rx=b"RX 678 9600 8N1 OK "+reply.hex().encode()+b"\n"
        r.usb=FakeUSB([ack,b"TX_DONE 234 8\n",rx[:16],rx[16:]])
        data=r.via_bridge(tx,200,2)
        self.assertEqual(c.parse(data,10,2),[0,250])
        self.assertEqual(r.usb.sent,[b"READ 10 3 200 2\n"])
        for bad in ([rx],[ack,rx],[b"TX 42 9600 8N1 0000\n"],[b"BUS_BUSY\n"]):
            r.usb=FakeUSB(bad)
            with self.assertRaises(IOError):
                r.via_bridge(tx,200,2)

    def test_direct_adapter(self):
        r=c.Reader(dict(port="test",bridge=False),10)
        raw=bytearray(bytes.fromhex("0a0304000000fa"))
        raw.extend(c.crc(raw).to_bytes(2,"little"))
        def read(n):
            chunk=bytes(raw[:min(n,2)])
            del raw[:len(chunk)]
            return chunk
        r.usb=SimpleNamespace(write=lambda x: self.assertEqual(x,c.request(10,200,2)),
                              flush=lambda:None,read=read)
        self.assertEqual(c.parse(r.direct(c.request(10,200,2)),10,2),[0,250])

    def test_blocks(self):
        data=[point(201+i*2) for i in range(17)]+[point(400),point(13985,"BLOCK",120)]
        plan=list(blocks(data))
        self.assertEqual([sum(n for _,n in b) for b in plan],[32,2,2,120])
        self.assertEqual(plan[-1],[(13984,120)])

    def test_inactive_and_exception(self):
        pts=[point(203),point(262,"U16",1),point(1404,"U16",1)]
        rows=[dict(start=202,count=2,state="success",data=[65535,65036],time="x"),
              dict(start=261,count=1,state="success",data=[0],time="y"),
              dict(start=1403,count=1,state="exception",data=19,time="z")]
        d=c.snapshot(pts,rows,"all",10,"test")
        self.assertEqual(d["ok"],2)
        self.assertEqual(d["words"],3)
        self.assertEqual(d["rows"][0]["text"],"Ei käytössä")
        self.assertEqual(d["rows"][2]["status"],"Modbus 0x13")
        self.assertIsNone(d["rows"][2]["value"])

    def test_stop_on_crc_or_timeout(self):
        for exc,status in [(c.BadCRC(),"crc"),(TimeoutError(),"timeout")]:
            def read(*args):
                raise exc
            records=[]
            with self.assertRaises(type(exc)):
                c.acquire(SimpleNamespace(read=read),[point(201),point(501)],threading.Event(),
                          lambda *_:None,records.append)
            self.assertEqual([x["state"] for x in records],[status])

    def test_service_rejects_writes_and_unknown_ports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"c203.json").write_text(json.dumps(dict(model="C203",version="1.5.4",points=[])))
            s=c.Service(root,root)
            with patch.object(c,"ports",return_value=[]):
                for name in ("write","apply","read"):
                    with self.assertRaises(ValueError):
                        s.handle(name,dict(port="/not-a-port",unit=10,mode="all"))

    def test_split_exception(self):
        pts=[point(201),point(203)]
        def read(a,n):
            if n>2 or a==202:
                raise c.DeviceException(19)
            return [0,5]
        rec=[]
        c.acquire(SimpleNamespace(read=read),pts,threading.Event(),lambda *_:None,rec.append)
        d=c.snapshot(pts,rec,"all",10,"test")
        self.assertEqual((d["ok"],d["words"],d["requests"]),(1,2,3))
        self.assertEqual(d["rows"][0]["value"],.5)
