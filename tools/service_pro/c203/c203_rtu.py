"""Ouman C203 1.5.4 over Modbus RTU. One physical adapter, one request in flight.

Reads use FC03. Settings marked writable in the map are written with FC16 after
the current value has been checked, and are read back afterwards.
"""
from __future__ import annotations
from datetime import datetime
import json
import os
from pathlib import Path
import struct
import threading
import time
import uuid

import serial
from serial.tools import list_ports
if __package__:
    from .c203_map import blocks
else:
    from c203_map import blocks

BRIDGE = "OpenHVAC-RTU-20261215.4"
QUICK = {201,203,205,207,209,211,213,215,217,262,272,278,541,720,739}
VALID = {"quick", "all"}


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def ports():
    out = []
    for p in list_ports.comports():
        if not p.device.startswith("/dev/cu.usb"):
            continue
        bridge = (p.vid,p.pid) == (0x303A,0x1001)
        if not bridge and p.vid not in (0x0403,0x1A86,0x10C4,0x067B,0x4348):
            continue
        out.append({"port":p.device, "bridge":bridge,
                    "title":("ESP32-S3" if bridge else "USB–RS485")+" · "+p.device})
    return sorted(out, key=lambda x:(not x["bridge"],x["port"]))


def crc(data):
    n = 0xffff
    for byte in data:
        n ^= byte
        for _ in range(8):
            n=(n>>1) ^ (0xa001 if n&1 else 0)
    return n


def request(unit,offset,count):
    if any(type(x) is not int for x in (unit,offset,count)) or not (
            1<=unit<=247 and 1<=count<=120 and 0<=offset<=65536-count):
        raise ValueError("Invalid register read")
    body=struct.pack(">BBHH",unit,3,offset,count)
    return body+struct.pack("<H",crc(body))


def write_request(unit,offset,words):
    if (any(type(x) is not int for x in (unit,offset,*words)) or not 1<=unit<=247
            or not 1<=len(words)<=4 or not 0<=offset<=65536-len(words)
            or any(not 0<=w<=0xffff for w in words)):
        raise ValueError("Invalid register write")
    body=struct.pack(f">BBHHB{len(words)}H",unit,16,offset,len(words),2*len(words),*words)
    return body+struct.pack("<H",crc(body))


def parse_write(data,unit,offset,count):
    if len(data)<5:
        raise IOError("Truncated RTU response")
    if crc(data):
        raise BadCRC("CRC error")
    if data[0]!=unit:
        raise IOError("Wrong slave address")
    if data[1]==0x90 and len(data)==5:
        raise DeviceException(data[2])
    if len(data)!=8 or data[1]!=16 or struct.unpack(">HH",data[2:6])!=(offset,count):
        raise IOError("Write acknowledgement does not match the request")


class DeviceException(Exception):
    def __init__(self,code):
        self.code=code
        super().__init__(f"Modbus 0x{code:02X}")


class BadCRC(IOError):
    pass


def parse(data,unit,count):
    if len(data)<5:
        raise IOError("Truncated RTU response")
    if crc(data):
        raise BadCRC("CRC error")
    if data[0]!=unit:
        raise IOError("Wrong slave address")
    if data[1]==0x83 and len(data)==5:
        raise DeviceException(data[2])
    if data[1]!=3 or data[2]!=2*count or len(data)!=5+2*count:
        raise IOError("Invalid response function or length")
    return list(struct.unpack(f">{count}H",data[3:-2]))


class Reader:
    def __init__(self,device,unit):
        self.port=device["port"]
        self.bridge=device["bridge"]
        self.unit=unit
        self.last=0
        self.active=False

    def __enter__(self):
        self.usb=serial.Serial(self.port,115200 if self.bridge else 9600,bytesize=8,
                               stopbits=1,parity="N",timeout=.06,write_timeout=1,exclusive=True)
        try:
            if self.bridge:
                self.console("STATUS","STATUS "+BRIDGE+" ")
                self.console("PASSIVE","CONFIG ",suffix=" PASSIVE")
                self.console("CONFIG 9600 8N1","CONFIG 9600 8N1 PASSIVE")
            self.quiet(.8)
            if self.bridge:
                self.active=True
                self.console("ENABLE_READ","CONFIG 9600 8N1 READ")
            return self
        except BaseException:
            self.__exit__(None,None,None)
            raise

    def __exit__(self,*args):
        try:
            if self.active:
                self.console("PASSIVE","CONFIG 9600 8N1 PASSIVE")
        finally:
            self.usb.close()

    def quiet(self,seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until or self.usb.in_waiting:
            if self.usb.read(1):
                raise IOError("Other traffic on the bus. Check the wiring.")

    def lines(self,timeout):
        until=time.monotonic()+timeout
        data=bytearray()
        while time.monotonic()<until:
            data.extend(self.usb.read_until(b"\n",size=640))
            if len(data)>640:
                raise IOError("Invalid USB message")
            if data.endswith(b"\n"):
                line=data.decode("ascii").strip()
                data.clear()
                if line.startswith(("REJECT","UART_ERROR","BUS_BUSY","TX_ERROR")):
                    raise IOError(line)
                if line:
                    yield line
        raise TimeoutError("USB or RTU response timeout")

    def console(self,cmd,prefix,suffix=""):
        self.usb.write((cmd+"\n").encode("ascii"))
        for line in self.lines(1.5):
            if line.startswith(prefix) and line.endswith(suffix):
                return
            if line.startswith("RX "):
                raise IOError("Other traffic on the bus")

    def via_bridge(self,tx,offset,count,command=None):
        self.usb.write((command or f"READ {self.unit} 3 {offset} {count}").encode("ascii")+b"\n")
        ack=done=False
        for line in self.lines(2.2):
            f=line.split()
            if f[0]=="TX":
                if len(f)!=5 or f[2:4]!=["9600","8N1"] or bytes.fromhex(f[4])!=tx:
                    raise IOError("Transmit acknowledgement does not match the request")
                ack=True
            elif f[0]=="TX_DONE":
                done=ack and len(f)==3 and f[-1]==str(len(tx))
            elif f[0]=="RX":
                if not done or len(f)!=6 or f[2:5]!=["9600","8N1","OK"]:
                    raise IOError("Invalid receive acknowledgement")
                return bytes.fromhex(f[5])

    def direct(self,tx):
        self.usb.write(tx)
        self.usb.flush()
        data=bytearray()
        end=time.monotonic()+2
        n=3
        while time.monotonic()<end:
            data.extend(self.usb.read(n-len(data)))
            if len(data)>=3:
                n=5 if data[1]&0x80 else 8 if data[1]==16 else 5+data[2]
                if len(data)==n:
                    return bytes(data)
        raise TimeoutError("RTU response timeout")

    def exchange(self,tx,offset,count,command=None):
        self.quiet(max(0,self.last+.65-time.monotonic()))
        try:
            return self.via_bridge(tx,offset,count,command) if self.bridge else self.direct(tx)
        except (OSError,ValueError):
            # A late reply would look like other traffic before the next request.
            until=time.monotonic()+1
            while time.monotonic()<until:
                self.usb.read(256)
            raise
        finally:
            self.last=time.monotonic()

    def read(self,offset,count):
        return parse(self.exchange(request(self.unit,offset,count),offset,count),self.unit,count)

    def write(self,offset,words):
        tx=write_request(self.unit,offset,list(words))
        data=self.exchange(tx,offset,len(words),
                           f"WRITE {self.unit} {offset} "+"".join(f"{w:04X}" for w in words))
        parse_write(data,self.unit,offset,len(words))


def encode(p,value):
    """Engineering value -> register words. Raises if the point is not a writable setting."""
    if not p.get("writable"):
        raise ValueError(f"{p['name']} is not a writable setting")
    if type(value) not in (int,float) or value!=value:
        raise ValueError("The value must be a number")
    enum=dict(item.split("=",1) for item in p["enum"].split(";") if "=" in item)
    if enum:
        if value!=int(value) or str(int(value)) not in enum:
            raise ValueError(f"Allowed values: {p['enum']}")
    elif not p["min"]<=value<=p["max"]:
        raise ValueError(f"{value} is outside {p['min']:g}…{p['max']:g}")
    raw=round(value*10**p["decimals"])
    if abs(raw-value*10**p["decimals"])>1e-6:
        raise ValueError(f"Precision is {p['decimals']} decimals")
    size=2*p["count"]
    data=raw.to_bytes(size,"big",signed=True) if p["kind"].startswith("S") else raw.to_bytes(size,"big")
    return list(struct.unpack(f">{p['count']}H",data))


def set_point(bus,p,value,expected,sending=None):
    """Write one setting. `expected` must equal the current value, or nothing is written.

    `sending(before)` is called just before the write. The write is sent once, and the readback
    decides the result, also when the acknowledgement was lost.
    """
    words=encode(p,value)
    before,text=decode(p,bus.read(p["offset"],p["count"]))
    if type(expected) not in (int, float) or before != expected:
        raise ValueError(f"Current value is {before}, not {expected}. Nothing was written.")
    result=dict(address=p["address"],name=p["name"],before=before,value=before,text=text,time=now())
    if before==value:
        return result
    if sending:
        sending(before)
    failed=(OSError,ValueError,DeviceException)
    after,problem=None,""
    try:
        bus.write(p["offset"],words)
    except failed as exc:
        problem=f" ({exc})"
    for _ in range(3):
        try:
            after,text=decode(p,bus.read(p["offset"],p["count"]))
            break
        except failed as exc:
            problem=problem or f" ({exc})"
    if after is None:
        raise IOError(f"{p['name']} was sent, but it could not be read back{problem}. "
                      "Read the setting before trying again.")
    if after!=value:
        raise IOError(f"Readback {after} differs from the written value {value}{problem}. Check the controller.")
    return dict(result,value=after,text=text,time=now())


def journaled(path,entry,write):
    """Run write(sending) and keep the change in the log at `path`.

    The entry is added before anything is sent, with the result "unknown", and again under the
    same ID when the readback has settled it. A lost connection therefore leaves an entry, and
    nothing is sent if the log cannot be written.
    """
    entry=dict(entry,id=uuid.uuid4().hex[:12],value=None,result="unknown")
    sent=False

    def add(**settled):
        with path.open("a",encoding="utf-8") as f:
            f.write(json.dumps(dict(entry,time=now(),**settled),ensure_ascii=False)+"\n")

    def sending(before):
        nonlocal sent
        entry["before"]=before
        add()
        sent=True

    def settle(**settled):
        try:
            if sent:
                add(**settled)
        except OSError:  # The first entry stays. The caller still gets the result of the write.
            pass

    try:
        result=write(sending)
    except Exception as exc:
        settle(error=str(exc) or type(exc).__name__)
        raise
    settle(value=result["value"],result="ok")
    return result


def decode(p,words):
    if len(words)!=p["count"]:
        raise ValueError("Wrong word count")
    if p["kind"]=="BLOCK":
        return None, "30 entries"
    raw=int.from_bytes(struct.pack(f">{len(words)}H",*words),"big",signed=p["kind"].startswith("S"))
    value=raw/(10**p["decimals"]) if p["decimals"] else raw
    enum=dict(item.split("=",1) for item in p["enum"].split(";") if "=" in item)
    if p["mask"]:
        return value, "Active" if raw & p["mask"] else "Inactive"
    return value,enum.get(str(raw),"")


def snapshot(points,records,mode,unit,port):
    data={}
    for rec in records:
        for i in range(rec["count"]):
            data[rec["start"]+i]=(rec["data"][i] if rec["state"]=="success" else None,rec)
    rows=[]
    for p in points:
        pairs=[data.get(i,(None,{})) for i in range(p["offset"],p["offset"]+p["count"])]
        words=[w for w,_ in pairs]
        failed=next((r for w,r in pairs if w is None),None)
        status="ok"
        if failed is None:
            value,text=decode(p,words)
        else:
            value,text=None,""
            status=(f"Modbus 0x{failed['data']:02X}" if failed.get("state")=="exception"
                    else failed.get("state","Not read"))
        rows.append(dict(p,words=words,value=value,text=text,status=status,
                         time=pairs[0][1].get("time")))
    by_addr={r["address"]:r for r in rows}
    for reg,circuit in ((203,262),(205,262),(209,278),(211,278),(215,541),(217,541)):
        r=by_addr.get(reg)
        if r and r["status"]=="ok":
            if by_addr.get(circuit,{}).get("value")==0:
                r["text"]="Not in use"
            elif r["value"]==-50:
                r["text"]="At lower limit"
    return dict(model="C203",version="1.5.4",mode=mode,unit=unit,port=port,
                start=records[0]["time"] if records else None,
                end=records[-1]["time"] if records else None,
                words=sum(w is not None for w,_ in data.values()),rows=rows,
                ok=sum(r["status"]=="ok" for r in rows),
                errors={k:sum(r["state"]==k for r in records)
                        for k in ("timeout","crc","exception","io")}, requests=len(records))


def acquire(reader,points,stop,progress,record):
    plan=list(blocks(points))
    def run(batch):
        if stop.is_set():
            raise InterruptedError("Read cancelled")
        start=batch[0][0]
        count=sum(n for _,n in batch)
        state="success"
        try:
            result=reader.read(start,count)
        except DeviceException as exc:
            state,result="exception",exc.code
        except (OSError,ValueError) as exc:
            state="timeout" if isinstance(exc,TimeoutError) else "crc" if isinstance(exc,BadCRC) else "io"
            record(dict(time=now(),start=start,count=count,state=state,data=str(exc)))
            raise
        record(dict(time=now(),start=start,count=count,state=state,data=result))
        if state=="exception" and len(batch)>1:
            mid=len(batch)//2
            run(batch[:mid])
            run(batch[mid:])
    progress(0,len(plan))
    for i,batch in enumerate(plan):
        run(batch)
        progress(i+1,len(plan))


def save(path,data):
    temp=path.with_suffix(".tmp")
    with temp.open("w",encoding="utf-8") as f:
        os.chmod(temp,0o600)
        json.dump(data,f,ensure_ascii=False)
    os.replace(temp,path)


class Service:
    def __init__(self,root,data):
        self.home=Path(data)/"C203"
        self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
        doc=json.loads((Path(root)/"c203.json").read_text(encoding="utf-8"))
        if doc["model"]!="C203" or doc["version"]!="1.5.4":
            raise ValueError("Wrong C203 map")
        self.points=doc["points"]
        self.lock=threading.Lock()
        self.stop=threading.Event()
        self.job=None
        self.state=dict(running=False,done=0,total=0,error="",mode="all")

    def progress(self,done,total):
        with self.lock:
            self.state.update(done=done,total=total)

    def worker(self,device,unit,mode):
        records=[]
        selected=[p for p in self.points if mode=="all" or p["address"] in QUICK]
        error=""
        try:
            with Reader(device,unit) as bus:
                acquire(bus,selected,self.stop,self.progress,records.append)
        except Exception as exc:
            error=str(exc) or type(exc).__name__
        try:
            result=snapshot(selected,records,mode,unit,device["port"])
            result["error"]=error
            result["records"]=records
            save(self.home/"latest.json",result)
            if not error:
                save(self.home/(mode+".json"),result)
        except Exception as exc:
            error=f"Saving failed. {exc}"
        finally:
            with self.lock:
                self.state.update(running=False,error=error)

    def handle(self,action,d):
        if action=="ports":
            return {"ports":ports()}
        if action=="status":
            with self.lock:
                return dict(self.state)
        if action=="cancel":
            self.stop.set()
            return {"ok":True}
        if action=="result":
            mode=d.get("mode","all")
            if mode not in VALID|{"latest"}:
                raise ValueError("Invalid snapshot")
            path=self.home/(mode+".json")
            if not path.is_file():
                return {"rows":[]}
            return json.loads(path.read_text(encoding="utf-8"))
        if action=="write":
            return self.write(d)
        if action!="read":
            raise ValueError("Unknown action")
        mode=d.get("mode")
        unit=d.get("unit")
        if mode not in VALID or type(unit) is not int or not 1<=unit<=247:
            raise ValueError("Check the read mode and address 1–247")
        device=next((x for x in ports() if x["port"]==d.get("port")),None)
        if not device:
            raise ValueError("The selected USB port was not found")
        with self.lock:
            if self.state["running"]:
                raise RuntimeError("A C203 read is already running")
            self.stop.clear()
            self.state=dict(running=True,done=0,total=0,error="",mode=mode)
            self.job=threading.Thread(target=self.worker,args=(device,unit,mode),daemon=False)
            self.job.start()
            return dict(self.state)

    def write(self,d):
        unit=d.get("unit")
        if type(unit) is not int or not 1<=unit<=247:
            raise ValueError("Check the address 1–247")
        p=next((x for x in self.points if x["address"]==d.get("address")),None)
        if p is None:
            raise ValueError("The register is not in the map")
        device=next((x for x in ports() if x["port"]==d.get("port")),None)
        if not device:
            raise ValueError("The selected USB port was not found")
        with self.lock:
            if self.state["running"]:
                raise RuntimeError("A C203 read is running. Wait for it to finish.")
            self.state["running"]=True
        try:
            entry=dict(address=p["address"],name=p["name"],written=d.get("value"),
                       unit=unit,port=device["port"])
            with Reader(device,unit) as bus:
                return journaled(self.home/"writes.jsonl",entry,lambda sending: set_point(
                    bus,p,d.get("value"),d.get("expected"),sending))
        finally:
            with self.lock:
                self.state["running"]=False

    def close(self):
        self.stop.set()
        if self.job:
            self.job.join()
