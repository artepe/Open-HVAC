#!/usr/bin/env python3
"""Local-only experimental Open HVAC Service Pro. No cloud, no automatic writes."""
import logging
from logging.handlers import RotatingFileHandler
import argparse, csv, io, json, math, os, re, secrets, socket, sqlite3, struct, sys, threading, time, uuid, webbrowser, subprocess, signal
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from decimal import Decimal
from contextlib import closing, contextmanager
from datetime import datetime
from connection_tools import profiles, usb_ports, lan_devices, connection_check, tcp_check, log_error
from mango import PROFILE as MANGO_PROFILE, REGISTERS as MANGO_REGISTERS, TIMEOUT as MANGO_TIMEOUT
from mango import ha_current_rows, ha_diagnostic_inputs, ha_snapshots, measurement, modbus_snapshots, websocket_url
import mango_mirror as mirror
import parameter_engine as engineering
from service_history import ServiceHistory, Transitions
from drivers.nibe_emmy.nibe_usb_driver import Console, REGISTER_IDS
from workbench import Recorder, Inventory, readings
from analysis_engine import Alarms, observations, pressure_ratio
from ai_diagnostics import AI
from thermodynamics import state_points
from waveshare_monitor import ReplyError, SessionView, monitor
from ouflex_tool import Ouflex
from eh800_tool import EH800
from ouflexc_tool import OuflexC
from eh203_tool import EH203
from mango_control_tool import MangoControl
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('OPENHVAC_DATA',str(Path.home()/'Library'/'Application Support'/'OpenHVAC Service Pro')))
DATA.mkdir(parents=True,exist_ok=True)
TOKEN=secrets.token_urlsafe(32)
# Verified against Genesis 12/14 index for common documented points, not field-validated individually.
# fc, zero-based address, name, divisor, signed, unit
THERMIA=[(4,5,'rpm',1,False,'rpm'),(4,7,'discharge',100,True,'°C'),(4,8,'condenser_in',100,True,'°C'),(4,9,'condenser_out',100,True,'°C'),(4,10,'brine_in',100,True,'°C'),(4,11,'brine_out',100,True,'°C'),(4,12,'supply',100,True,'°C'),(4,13,'outdoor',100,True,'°C'),(4,15,'dhw',100,True,'°C'),(4,39,'condenser_pump',100,False,'%'),(4,44,'brine_pump',100,False,'%'),(4,122,'bubble',100,True,'°C'),(4,124,'evap',100,True,'°C'),(4,125,'superheat',100,True,'K'),(4,126,'subcool',100,True,'K'),(4,127,'low_pressure',100,True,'bar(g)'),(4,128,'high_pressure',100,True,'bar(g)'),(4,129,'liquid',100,True,'°C'),(4,130,'suction',100,True,'°C'),(4,315,'eev',100,False,'%'),(4,319,'inverter_temp',1,True,'°C'),(2,9,'alarm_high_pressure',1,False,''),(2,10,'alarm_low_pressure',1,False,''),(2,11,'alarm_discharge',1,False,''),(2,23,'alarm_inverter',1,False,''),(2,26,'alarm_superheat',1,False,''),(2,27,'alarm_ratio',1,False,''),(2,66,'alarm_total',1,False,''),(2,75,'alarm_communication',1,False,'')]
# F1355 register identities from the project's passive bus / EMMY evidence; zero is ambiguous on RI.
NIBE=[(40004,'outdoor',10,'°C'),(40015,'brine_in',10,'°C'),(40016,'brine_out',10,'°C'),(40071,'supply',10,'°C'),(40152,'return',10,'°C'),(43005,'degree_minutes',10,''),(43009,'target_supply',10,'°C'),(45001,'alarm_nibe',1,''),(43091,'compressor_status',1,''),(43136,'compressor_frequency',10,'Hz'),(47007,'curve',1,'')]
LABELS={'rpm':'Compressor','discharge':'Discharge gas','condenser_in':'Condenser in','condenser_out':'Condenser out','brine_in':'Brine in','brine_out':'Brine out','supply':'Supply water','return':'Return water','outdoor':'Outdoor temperature','dhw':'Hot water top','condenser_pump':'Charge pump','brine_pump':'Brine pump','bubble':'Condensing temperature (bubble)','evap':'Evaporating temperature (dew)','superheat':'Superheat','subcool':'Subcooling','low_pressure':'Suction pressure','high_pressure':'Condensing pressure','liquid':'Liquid line','suction':'Suction gas','eev':'Expansion valve','inverter_temp':'Inverter temperature','alarm_high_pressure':'High pressure alarm','alarm_low_pressure':'Low pressure alarm','alarm_discharge':'Discharge gas alarm','alarm_inverter':'Inverter alarm','alarm_superheat':'Superheat alarm','alarm_ratio':'Pressure ratio alarm','alarm_total':'General alarm','alarm_communication':'Inverter communication alarm','alarm_nibe':'NIBE alarm register','curve':'S1 heating curve','degree_minutes':'Degree minutes','target_supply':'Supply water target'}
class ModbusError(Exception):
    def __init__(self, exception_code):
        self.code = f'MODBUS_EXCEPTION_0x{exception_code:02X}'
        super().__init__(f'Modbus exception {exception_code}')

def signed(v): return v-65536 if v>=32768 else v

def exact(sock,n,deadline):
    out=bytearray()
    while len(out)<n:
        left=deadline-time.monotonic()
        if left<=0: raise TimeoutError('Modbus response timed out')
        sock.settimeout(left); part=sock.recv(n-len(out))
        if not part: raise ConnectionError('Connection lost')
        out.extend(part)
    return bytes(out)

class TCP:
    def __init__(self,c): self.c=c; self.tid=secrets.randbelow(65536) if c['mode']=='mango' else 0; self.sock=None; self.timeout=c.get('timeout',3)
    def __enter__(self): self.sock=socket.create_connection((self.c['host'],self.c['port']),timeout=self.timeout); return self
    def __exit__(self,*a): self.sock.close()
    def request(self,pdu):
        if pdu[0] not in (1, 2, 3, 4):
            raise ValueError('Physical Modbus TCP is read-only')
        self.tid=(self.tid+1)%65536; u=self.c['unit']; self.sock.settimeout(self.timeout)
        self.sock.sendall(struct.pack('>HHHB',self.tid,0,len(pdu)+1,u)+pdu)
        deadline=time.monotonic()+self.timeout
        t,p,n,uid=struct.unpack('>HHHB',exact(self.sock,7,deadline))
        if (t,p,uid)!=(self.tid,0,u) or not 3<=n<=254: raise ConnectionError('Invalid MBAP header')
        return check_pdu(pdu,exact(self.sock,n-1,deadline))
    def read(self,fc,a,n=1): return read_words(self,fc,a,n)

def check_pdu(p,r):
    if len(r)==2 and r[0]==(p[0]|128): raise ModbusError(r[1])
    if not r or r[0]!=p[0]: raise ConnectionError('Invalid function response')
    return r

def read_words(client,fc,a,n):
    if fc not in (1,2,3,4) or not 1<=n<=16 or not 0<=a<=65536-n: raise ValueError('Invalid read range')
    pdu = struct.pack('>BHH', fc, a, n)
    r = check_pdu(pdu, client.request(pdu))
    count = (n+7)//8 if fc<=2 else n*2
    if len(r)!=count+2 or r[1]!=count:
        raise ReplyError('MODBUS_BYTE_COUNT', f'Expected {count} data bytes, got {len(r)-2}')
    return [(r[2+i//8]>>(i%8))&1 for i in range(n)] if fc<=2 else list(struct.unpack('>'+'H'*n,r[2:]))

def crc16(b):
    c=65535
    for v in b:
        c^=v
        for _ in range(8): c=(c>>1)^0xA001 if c&1 else c>>1
    return c

class RTU:
    def __init__(self,c): self.c=c
    def __enter__(self):
        import serial
        from serial.tools.list_ports import comports
        if any(p.device==self.c['serial'] and (p.vid,p.pid)==(0x03eb,0x6119) for p in comports()): raise ValueError('NIBE EMMY COM is not a Modbus RTU adapter')
        self.s=serial.Serial(self.c['serial'],baudrate=self.c['baud'],parity=self.c['parity'],stopbits=self.c['stopbits'],timeout=1.5,write_timeout=1,exclusive=True); return self
    def __exit__(self,*a): self.s.close()
    def request(self,p):
        if p[0] not in (1,2,3,4): raise ValueError('RTU is read-only')
        time.sleep(max(.02,4*11/self.c['baud'])); self.s.reset_input_buffer(); q=bytes([self.c['unit']])+p; q+=struct.pack('<H',crc16(q)); self.s.write(q); self.s.flush()
        h=self.s.read(3)
        if len(h)!=3 or h[0]!=self.c['unit']: raise ConnectionError('No RTU response or wrong address')
        if h[1]==(p[0]|128): rest=self.s.read(2)
        else:
            if h[1]!=p[0] or not 1<=h[2]<=32: raise ConnectionError('RTU response error')
            rest=self.s.read(h[2]+2)
        q=h+rest
        if len(rest)<2 or crc16(q[:-2])!=int.from_bytes(q[-2:],'little'): raise ConnectionError('RTU CRC error')
        return check_pdu(p,q[1:-2])
    def read(self,fc,a,n=1): return read_words(self,fc,a,n)

class Nibe:
    def __init__(self,c): self.c=c; self.s=None; self.armed=False
    def __enter__(self):
        if sys.platform!='darwin': raise RuntimeError('Physical EMMY USB is macOS only')
        import serial, fcntl, termios
        from serial.tools.list_ports import comports
        ports=[p for p in comports() if (p.vid,p.pid,p.product)==(0x03eb,0x6119,'NIBE EMMY COM') and p.device.startswith('/dev/cu.usbmodem')]
        if self.c.get('serial'): ports=[p for p in ports if p.device==self.c['serial']]
        if len(ports)!=1: raise RuntimeError('Exactly one identified NIBE EMMY COM USB port is needed')
        port=ports[0]; p=port.device
        self.device = 'serial:'+port.serial_number if port.serial_number else 'session:'+self.c.get('session_id','')+':'+p
        check=subprocess.run(['lsof','-t',p,p.replace('/cu.','/tty.')],capture_output=True)
        if check.returncode not in (0,1) or check.stdout or check.stderr: raise RuntimeError('Could not confirm the USB port is free')
        self.s=serial.Serial(baudrate=115200,timeout=.1,write_timeout=1,exclusive=True); self.s.rts=False; self.s.dtr=False; self.s.port=p
        try:
            self.s.open(); fcntl.ioctl(self.s.fileno(),termios.TIOCEXCL); self.s.dtr=True; self.armed=True; self.set_rts(True); time.sleep(.2)
            self.console = Console(lambda frame: self.exchange(frame[:-2].decode('ascii')).encode('ascii') + b'\r\n')
            ident = self.console.identity()
            self.identity = f"{ident['brand']}, version: {ident['firmware']}, {ident['product']}"
            if not engineering.NIBE_IDENTITY.fullmatch(self.identity):
                raise RuntimeError('USB model or firmware does not match')
            return self
        except BaseException:
            self.__exit__(); raise
    def set_rts(self,v):
        import array, fcntl, termios
        self.s.rts=v; flags=array.array('i',[0]); fcntl.ioctl(self.s.fileno(),termios.TIOCMGET,flags,True)
        if bool(flags[0]&termios.TIOCM_RTS)!=v: raise RuntimeError('RTS state not confirmed')
    def __exit__(self,*a):
        if self.s and self.s.is_open:
            try:
                if self.armed:
                    self.set_rts(False)
                    if self.s.write(b'\r\n')!=2: raise RuntimeError('Incomplete disarm')
                    end=time.monotonic()+1
                    while self.s.out_waiting:
                        if time.monotonic()>end: raise RuntimeError('Disarm did not clear')
                        time.sleep(.01)
                    time.sleep(.1)
            except Exception as e: raise RuntimeError('USB disarm uncertain. Keep USB connected, do not reset, check the device. '+str(e)) from e
            finally: self.s.close()
    def exchange(self,cmd):
        q=cmd.encode('ascii')+b'\r\n'
        if len(q)>63 or self.s.write(q)!=len(q): raise RuntimeError('Incomplete USB request')
        end=time.monotonic()+3; b=bytearray()
        while time.monotonic()<end and len(b)<512:
            b.extend(self.s.read(1))
            if b.endswith(b'\r\n'): return b[:-2].decode('ascii')
        raise TimeoutError('USB response uncertain; no automatic reconnect')
    def read(self,ids):
        if not 1<=len(ids)<=9 or any(i not in [r[0] for r in NIBE] for i in ids): raise ValueError('RI register not allowed')
        if all(i in REGISTER_IDS for i in ids):
            values = self.console.registers(ids)
            return [values[i] for i in ids]
        if ids != [47007]:
            raise ValueError('RI query does not match the verified format')
        r=self.exchange('RI '+' '.join(map(str,ids)))
        if not re.fullmatch(r'-?\d{1,10}(?: +-?\d{1,10}){'+str(len(ids)-1)+r'} *',r): raise RuntimeError('Invalid RI response format')
        return list(map(int,r.split()))
    def write_curve(self,v):
        if type(v) is not int or v not in (6,7) or not engineering.NIBE_IDENTITY.fullmatch(self.identity): raise ValueError('Only field display values 6 and 7')
        if self.exchange('WI 47007 '+str(v)).strip()!='1': raise RuntimeError('WI acknowledgement uncertain')

def numeric(x,lo,hi):
    v=float(x)
    if not math.isfinite(v) or not lo<=v<=hi: raise ValueError('Value outside the allowed range')
    return v

def integer(x,lo,hi):
    v=numeric(x,lo,hi)
    if v!=int(v): raise ValueError('A whole number is needed')
    return int(v)

def tempword(x):
    v=Decimal(str(x))*100
    if not v.is_finite() or not 0<=v<=8000 or v!=v.to_integral_value(): raise ValueError('0–80 °C, at most 2 decimals')
    return int(v)

def config(d, *, require_authorization=True):
    mode=d.get('mode','demo')
    if mode not in ('demo','thermia','nibe','nibe_tcp','ouman','tcp','rtu','waveshare','mango'): raise ValueError('Unknown connection type')
    c={'mode':mode,'host':str(d.get('host','')).strip(),'port':integer(d.get('port',502),1,65535),'unit':integer(d.get('unit',1),1,247),'interval':numeric(d.get('interval',10),5,120),'serial':str(d.get('serial','')).strip(),'baud':integer(d.get('baud',9600),1200,115200),'parity':str(d.get('parity','N')),'stopbits':integer(d.get('stopbits',1),1,2),'fc':integer(d.get('fc',4),1,4),'address':integer(d.get('address',0),0,65535),'count':integer(d.get('count',1),1,16)}
    if mode=='mango':
        c['transport'] = d.get('transport', 'ha')
        if c['transport'] not in ('ha','modbus','mirror'):
            raise ValueError('Unknown Mango connection method')
        if c['transport']=='ha':
            c['ha_url'] = websocket_url(d.get('ha_url') or '')
            for field in ('grid_power_entity','liquid_temperature_entity'):
                c[field] = str(d.get(field) or '').strip()
                if c[field] and not re.fullmatch(r'sensor\.[a-z0-9_]{1,120}', c[field]):
                    raise ValueError('Enter the measurement sensor entity')
        if c['transport']=='mirror':
            c['mirror_url'] = mirror.snapshot_url(d.get('mirror_url') or '')
            c['interval'] = mirror.POLL_SECONDS
        c['timeout'] = MANGO_TIMEOUT
    if mode=='nibe_tcp':
        c['model'] = d.get('model')
        if c['model'] not in ('S1155', 'S1255', 'S1156', 'S1256'):
            raise ValueError('Choose a documented NIBE S model')
    if c['parity'] not in ('N','E','O'): raise ValueError('Invalid parity')
    if (mode in ('thermia','nibe_tcp','tcp','waveshare') or (mode=='mango' and c['transport']=='modbus')) and (not c['host'] or len(c['host'])>253 or not re.fullmatch(r'[A-Za-z0-9.:%_-]+',c['host'])): raise ValueError('Enter the device IP or host')
    if mode in ('tcp','rtu','waveshare') and c['address']+c['count']>65536: raise ValueError('Address range exceeds 65535')
    if mode=='rtu':
        supported=('/dev/cu.',) if sys.platform=='darwin' else ('/dev/serial/by-id/','/dev/ttyUSB','/dev/ttyACM')
        if not c['serial'].startswith(supported):
            raise ValueError('Choose a local USB-RS485 port')
    if require_authorization and mode!='demo' and d.get('authorized') is not True: raise ValueError('Confirm access to the device')
    return c

def row(key,value,unit='',raw=None,quality='candidate',address=''):
    return dict(key=key,label=LABELS.get(key,key),value=value,unit=unit,raw=raw,quality=quality,address=address)

def decode(v,div,sgn,name):
    if sgn and v in (32768,32769): return None
    if sgn: v=signed(v)
    v=v/div
    if name in ('condenser_pump','brine_pump','eev') and not 0<=v<=100: return None
    return v

def get_thermia(x, stopping=lambda: False):
    version=x.read(4,57,3); time.sleep(.2); control=x.read(4,311,3)
    if version[0] not in (12,14) and version[:2] != [17,1]: raise ValueError('Decoding only for Genesis 12/14. Use a generic Modbus read for others: '+str(version))
    rows=[]
    version_key = '17.1' if version[0]==17 else str(version[0])
    documented = {(p[0],p[1]) for p in engineering.THERMIA['versions'][version_key]}
    for fc,a,key,div,sgn,unit in THERMIA:
        if version[0]==17 and (fc,a) not in documented: continue
        if stopping(): break
        time.sleep(.2)
        try:
            v=x.read(fc,a)[0]; value=decode(v,div,sgn,key)
            rows.append(row(key,value,unit,v,'candidate' if value is not None else 'sentinel',f'FC{fc:02d}/{a}'))
        except ModbusError as e: rows.append(row(key,None,unit,None,str(e),f'FC{fc:02d}/{a}'))
    if (version, control) == ([12, 1, 10], [12, 1, 5]) and not stopping():
        for address, raw in enumerate(x.read(3, 6, 7), 6):
            rows.append(row(f'curve_{address}', raw / 100 if 0 <= raw <= 8000 else None,
                            '°C', raw, 'candidate', f'FC03/{address}'))
    return 'Genesis '+'.'.join(map(str,version))+' / '+'.'.join(map(str,control)),rows


def get_nibe_tcp(client, model, stopping):
    rows = []
    for address, key, label in engineering.NIBE_POINTS_TCP:
        if stopping():
            break
        try:
            raw = client.read(4, address)[0]
            value = decode(raw, 10, True, key)
            rows.append(dict(row(key, value, '°C', raw, 'candidate' if value is not None else 'sentinel',
                                 f'FC04/{address}'), label=label))
        except ModbusError as error:
            rows.append(dict(row(key, None, '°C', None, error.code, f'FC04/{address}'), label=label))
        time.sleep(0.03)
    return 'NIBE ' + model + ' · selected profile', rows

def get_nibe(x, stopping=lambda: False):
    result=[]
    # Single-register queries match documented trace; avoid assuming multi-register physical behavior.
    for a,key,div,unit in NIBE:
        if stopping(): break
        v=x.read([a])[0]; value=v/div if v not in (-32768,-32767) else None
        result.append(row(key,value,unit,v,'zero_ambiguous' if v==0 else 'field_candidate',str(a))); time.sleep(.2)
    return x.identity,result

def demo(t):
    vals={'rpm':4450+160*math.sin(t/15),'discharge':83+3*math.sin(t/18),'condenser_in':29+math.sin(t/25),'condenser_out':35+math.sin(t/25),'brine_in':4.2,'brine_out':-1.6,'supply':34.1,'outdoor':2.8,'dhw':51.4,'condenser_pump':78,'brine_pump':70,'bubble':39.2,'evap':-5.3,'superheat':5.4,'subcool':4.6,'low_pressure':5.8,'high_pressure':22.5,'liquid':34.6,'suction':.1,'eev':42,'inverter_temp':44}
    return 'SIMULATION / not a physical device',[row(k,round(vals.get(k,0),2),u,None,'simulated',f'FC{fc:02d}/{a}') for fc,a,k,d,s,u in THERMIA]

def diagnostics(rows):
    v={r['key']:r['value'] for r in rows if r['value'] is not None and r['quality']!='zero_ambiguous'}; derived={}; findings=[]
    for key,a,b in [('Condenser ΔT','condenser_out','condenser_in'),('Brine ΔT','brine_in','brine_out'),('Heating network ΔT','supply','return'),('Calculated superheat','suction','evap'),('Calculated subcooling','bubble','liquid'),('Condenser approach','bubble','condenser_out')]:
        if a in v and b in v: derived[key]=round(v[a]-v[b],2)
    for r in rows:
        if r['key'].startswith('alarm_') and r['value'] not in (None,0): findings.append({'level':'alarm','text':r['label']+': '+str(r['value'])+'. Compare with the physical controller and the manufacturer fault code.'})
    if v.get('rpm',0)>0:
        if 'superheat' in v and v['superheat']<=0: findings.append({'level':'warn','text':'Superheat ≤ 0 K: check measurement quality, EEV and operating mode. Not a refrigerant charge diagnosis.'})
        if 'condenser_out' in v and 'condenser_in' in v and v['condenser_out']<v['condenser_in']: findings.append({'level':'warn','text':'Negative condenser temperature difference. Check the sensors and operating mode.'})
    missing=sum(r['value'] is None or r['quality']=='zero_ambiguous' for r in rows)
    if missing: findings.append({'level':'warn','text':f'{missing} points missing or unclear. Not a complete health report.'})
    if not findings: findings=[{'level':'info','text':'No alarm seen in these points. Not a full condition report.'}]
    return derived,findings

def database():
    db=sqlite3.connect(DATA/'history.sqlite3')
    db.execute('CREATE TABLE IF NOT EXISTS samples(session TEXT, time REAL, data TEXT)')
    db.execute('CREATE INDEX IF NOT EXISTS samples_session ON samples(session,time)')
    db.execute('CREATE TABLE IF NOT EXISTS waveshare_events(session TEXT, data TEXT)')
    db.execute('CREATE INDEX IF NOT EXISTS waveshare_events_session ON waveshare_events(session)')
    return db

def thermo_plan(x,d):
    ver=x.read(4,57,3); ctrl=x.read(4,311,3)
    if ver!=[12,1,10] or ctrl!=[12,1,5]: raise ValueError('Writes only for Genesis 12.1.10 / 12.1.5, not yet verified on hardware')
    coords=[signed(z) for z in x.read(4,20,7)]; limits=x.read(3,3,2); curve=x.read(3,6,7)
    if not all(a>b for a,b in zip(coords,coords[1:])) or not 0<=limits[1]<=limits[0]<=8000 or not all(0<=z<=8000 for z in curve): raise ValueError('The curve structure is not as expected')
    p=integer(d['point'],1,7); old=tempword(d['expected']); new=tempword(d['value']); lo=tempword(d['min']); hi=tempword(d['max']); method=integer(d.get('method',6),6,16)
    if method not in (6,16) or not max(lo,limits[1])<=new<=min(hi,limits[0]) or curve[p-1]!=old or not 0<abs(new-old)<=100: raise ValueError('Value, old value, step or limits do not match')
    proposed=curve[:]; proposed[p-1]=new
    if any(a>b for a,b in zip(proposed,proposed[1:])): raise ValueError('The curve must rise from warm to cold')
    return dict(version=ver,control=ctrl,coords=coords,limits=limits,curve=curve,proposed=proposed,point=p,address=5+p,method=method,expected=old,value=new,site=[lo,hi])

class SimulatedCurve:
    def __init__(self):
        self.curve = [2400, 2800, 3200, 3600, 4000, 4400, 4800]

    def read(self, fc, address, count):
        return {(4,57):[12,1,10], (4,311):[12,1,5], (4,20):[20,10,5,0,65531,65526,65516],
                (3,3):[5500,2000], (3,6):self.curve[:]}[fc,address]


def simulate_thermia(request):
    client = SimulatedCurve()
    plan = thermo_plan(client, request)
    client.curve[plan['point'] - 1] = plan['value']
    actual = client.read(3, 6, 7)
    return {'quality': 'simulated', 'plan': plan, 'readback': actual, 'matches': actual == plan['proposed']}


class Engine:
    def __init__(self):
        self.lock=threading.RLock();self.io=threading.Lock();self.stop=threading.Event();self.thread=None;self.c=None;self.session=None;self.latest={};self.hist=[];self.pending=None;self.blocked=False;self.serial_blocked=False
        self.wave = None
        self.write_session = None
        self.parameter_values = {}
        self.parameter_scope = None
        self.tuya_inflight = False
        self.ha_parameter_values = {}
        self.journal = engineering.Journal(database)
        self.recorder = Recorder(database)
        self.inventory = Inventory()
        self.alarms = Alarms(database)
        self.ai = AI(database,self.recorder)
        self.service_history = ServiceHistory(database)
        self.transitions = Transitions()

    def start(self,c, *, single_read=False, ha_token=None):
        if c['mode']=='mango' and c['transport']=='ha' and not ha_token:
            raise ValueError('Enter a Home Assistant access token')
        if single_read and c['mode'] != 'waveshare':
            raise ValueError('A single read needs the Waveshare profile')
        with self.lock:
            if self.tuya_inflight:
                raise ValueError('Wait for the Tuya read to finish')
            if self.thread and self.thread.is_alive(): raise ValueError('Stop the previous connection first')
            if self.blocked: raise ValueError('A previous write is uncertain. Check the physical state before restarting the program.')
            if c['mode']=='nibe' and self.serial_blocked: raise ValueError('USB session uncertain. Check the controller before restarting the app.')
            self.recorder.end(self.session)
            self.session=str(uuid.uuid4())
            self.inventory = Inventory()
            with self.alarms.lock:
                self.alarms.runtime.clear()
            self.c=dict(c, session_id=self.session)
            self.hist=[];self.pending=None;self.stop=threading.Event()
            self.write_session = self.parameter_scope = None
            self.parameter_values = {}
            self.ha_parameter_values = {}
            self.transitions = Transitions()
            self.wave = SessionView() if c['mode'] == 'waveshare' else None
            self.latest={'status':'connecting','mode':c['mode'],'rows':[]}
            target = self.loop if self.wave is None else self.waveshare_loop
            kwargs = {'single_read':single_read} if self.wave else {}
            if c['mode']=='mango':
                target, kwargs = self.mango_loop, {'ha_token':ha_token}
            self.thread = threading.Thread(target=target, kwargs=kwargs, daemon=True)
            self.thread.start()
    def disconnect(self):
        with self.lock:
            self.stop.set(); self.pending=None; self.write_session=None
            self.recorder.end(self.session)
            if not self.thread or not self.thread.is_alive(): self.latest={'status':'stopped','mode':self.c['mode'] if self.c else None,'rows':[]}
    def publish(self,identity,rows, **metadata):
        ts=time.time()
        if metadata.get('mango_ha'):
            rows=ha_current_rows(rows,ts)
        derived,findings=(diagnostics(rows) if self.c['mode']!='mango' else ({},[])); sample={'status':'live','mode':self.c['mode'],'identity':identity,'time':ts,'rows':rows,'derived':derived,'findings':findings}
        sample.update(metadata)
        sample['device_profile'] = {'model':self.c.get('model') or identity,
                                    'firmware':identity.rsplit('version:',1)[-1].split(',')[0].strip()
                                    if self.c['mode']=='nibe' and 'version:' in identity else
                                    identity.removeprefix('Genesis ') if self.c['mode']=='thermia' else None,
                                    'source':self.c.get('transport',self.c['mode'])}

        values = {row['key']: row['value'] for row in rows}
        if 'snapshot_fresh' in metadata:
            sample['status'] = 'live' if metadata['snapshot_fresh'] else 'stale'
            sample['mango_diagnostics'] = mirror.diagnostics(rows)
            values.update({item['key']: item['value'] for item in sample['mango_diagnostics']})
        with self.lock:
            pref = self.recorder.prefs
            selected = set(pref.get('selection',[])+pref.get('cards',[]))
            cop = pref.get('cop_source')
            if cop:
                selected.add(cop)
            with closing(database()) as db:
                for payload, in db.execute('SELECT payload FROM workbench_rules'):
                    selected.update(test['key'] for test in json.loads(payload)['tests'])
            extras = list(self.inventory.rows(ts, selected)) if metadata.get('mango_ha') else []
        sample['workbench_entities'] = extras
        ha_inputs = ha_diagnostic_inputs(rows, ts) if metadata.get('mango_ha') else []
        if metadata.get('mango_ha'):
            for extra in extras:
                if extra['key']==cop and extra['value'] is not None and extra['unit'] in ('W','kW'):
                    ha_inputs = [r for r in ha_inputs if r['key']!='mango_grid_input_kw']
                    ha_inputs.append(dict(extra,key='mango_grid_input_kw',unit='kW',
                                          value=extra['value']/1000 if extra['unit']=='W' else extra['value']))
            sample['mango_diagnostics'] = mirror.diagnostics(ha_inputs)
            values.update({item['key']: item['value'] for item in sample['mango_diagnostics']})
        with closing(database()) as db, db:
            self.recorder.capture(db,self.session,sample,self.c.get('transport',self.c['mode']))
            if not self.stop.is_set() and self.c['mode']!='demo':
                self.alarms.evaluate(db,self.session,ts,readings(sample,ts))
            if 'snapshot_fresh' in metadata:
                self.transitions.record(db, self.session, rows)
            elif metadata.get('mango_ha'):
                accepted = {row['key']: row for row in ha_inputs}
                self.transitions.record(db,self.session,[accepted.get(row['key'],row) for row in rows])
        with self.lock: self.latest=sample; self.hist.append({'time':ts,'values':values}); self.hist=self.hist[-360:]
    def loop(self):
        c=self.c
        try:
            # Keep one EMMY session for polling. Serial protocol errors stop, never reconnect automatically.
            if c['mode']=='nibe':
                with self.io:
                    with Nibe(c) as x: snapshot=get_nibe(x,self.stop.is_set)
                    if self.stop.is_set(): return
                    self.publish(*snapshot)
                # USB is a one-shot snapshot until persistent polling is hardware validated.
                with self.lock: self.latest['status']='snapshot'
                return
            while not self.stop.is_set():
                with self.io:
                    if self.stop.is_set(): break
                    if c['mode']=='demo': self.publish(*demo(time.time()))
                    elif c['mode']=='ouman':
                        from drivers.ouman.readonly import NAMES, open_measurements
                        measured = open_measurements(c['serial']).measurements()
                        if len(measured) != 28:
                            raise ValueError('The EH-800 measurement reply does not have the expected 28 points')
                        rows = [dict(row(f'ouman_{index}', value, '°C' if unit.lower()=='c' else unit,
                                         None, 'research_measurement', f'MEASUREMENTS/{index}'),
                                     label=NAMES.get(index, f'Measurement {index}'))
                                for index, (value, unit) in enumerate(measured, 1)]
                        if not self.stop.is_set(): self.publish('Ouman EH-800 · USB', rows)
                    elif c['mode']=='nibe_tcp':
                        with TCP(c) as x: snapshot=get_nibe_tcp(x,c['model'],self.stop.is_set)
                        if not self.stop.is_set(): self.publish(*snapshot)
                    elif c['mode']=='thermia':
                        with TCP(c) as x: snapshot=get_thermia(x,self.stop.is_set)
                        if not self.stop.is_set(): self.publish(*snapshot)
                    else:
                        with (TCP(c) if c['mode']=='tcp' else RTU(c)) as x:
                            vals=x.read(c['fc'],c['address'],c['count']);self.publish('Generic Modbus / raw values',[row(f'FC{c["fc"]:02d}/{c["address"]+i}',v,'',v,'raw_only',str(c['address']+i)) for i,v in enumerate(vals)])
                self.stop.wait(c['interval'])
        except Exception as e:
            failure = log_error(e, c['mode'], c['host'], c['port'])
            with self.lock:
                self.latest={'status':'error','mode':c['mode'],'error':str(e),'code':failure['code'],'rows':[]};self.pending=None
                if c['mode']=='nibe': self.serial_blocked=True
        finally:
            with self.lock:
                if self.stop.is_set() and self.latest.get('status')!='error': self.latest={'status':'stopped','mode':c['mode'],'rows':[]}
    def mango_loop(self, *, ha_token):
        c = self.c
        if c['transport'] == 'mirror':
            self.mirror_loop(c['mirror_url'])
            return
        via_ha = c['transport']=='ha'
        identity = 'Mango R290 · ' + ('Home Assistant' if via_ha else 'Modbus TCP')
        def update_parameters(states, registry):
            values = engineering.ha_mango_parameters(states, registry, time.time())
            with self.lock:
                self.ha_parameter_values = values
        def observe(event, first, second):
            with self.lock:
                if event=='initial':
                    self.inventory.reset(first,second)
                elif event=='state':
                    self.inventory.update(first,second)
                else:
                    self.inventory.set_devices(first)
        stream = (ha_snapshots(c, self.stop, ha_token, update_parameters, observe) if via_ha
                  else modbus_snapshots(c, self.stop, TCP, ModbusError))
        try:
            with closing(stream):
                for rows in stream:
                    if not self.stop.is_set():
                        self.publish(identity, rows, mango_ha=via_ha)
        except Exception as error:
            if not self.stop.is_set():
                message = str(error) if not via_ha or isinstance(error, ConnectionError) else (
                    f'Home Assistant WebSocket: {type(error).__name__}')
                with self.lock:
                    self.latest = dict(status='error', mode='mango', error=message, rows=[])
        finally:
            if self.stop.is_set():
                with self.lock:
                    self.latest = dict(status='stopped', mode='mango', rows=[])

    def mirror_loop(self, url):
        previous = {}
        deadline = time.monotonic()
        try:
            while not self.stop.is_set():
                try:
                    snapshot = mirror.fetch_snapshot(url)
                    rows, metadata = mirror.normalize(snapshot, previous, time.time())
                    if self.stop.is_set():
                        return
                    self.publish('Mango R290 · Modbus Mirror HTTP', rows, **metadata)
                    previous = {row['key']: row for row in rows}
                except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as error:
                    with self.lock:
                        self.latest = dict(self.latest, status='error', snapshot_fresh=False,
                                           error=f'Mirror HTTP snapshot failed ({type(error).__name__})')
                deadline += mirror.POLL_SECONDS
                while deadline < time.monotonic():
                    deadline += mirror.POLL_SECONDS
                if self.stop.wait(max(0, deadline - time.monotonic())):
                    return
        finally:
            with self.lock:
                self.latest = dict(status='stopped', mode='mango', rows=[])

    def waveshare_loop(self, *, single_read):
        c, session, view = self.c, self.session, self.wave
        attempt = 0
        try:
            with closing(database()) as db:
                def emit(event, **fields):
                    nonlocal attempt
                    if event == 'connecting':
                        attempt = fields['attempt']
                    record = dict(session=session, time=time.time(), event=event, connection=attempt,
                                  host=c['host'], port=c['port'], **fields)
                    with db:
                        db.execute('INSERT INTO waveshare_events VALUES(?,?)',
                                   (session, json.dumps(record, ensure_ascii=False)))
                    with self.lock:
                        view.update(record)
                        if event == 'read':
                            view.rows = [row(f"FC{fields['fc']:02d}/{address}", value, '', value,
                                             'matched_wire', str(address))
                                         for address, value in enumerate(fields['values'], fields['address'])]
                            self.latest['time'] = record['time']

                try:
                    monitor(c, self.stop, emit, read_words, single_read=single_read)
                except ModbusError as error:
                    emit('error', **log_error(error, 'modbus_read', c['host'], c['port']))
                if self.stop.is_set():
                    emit('stopped')
                elif view.status == 'read':
                    emit('complete')
        except Exception as error:
            failure = log_error(error, 'waveshare_session', c['host'], c['port'])
            with self.lock:
                view.update({'event': 'error', **failure})

    def state(self):
        with self.lock:
            state = {**self.latest,'session':self.session,'history':self.hist,
                     'connected':bool(self.thread and self.thread.is_alive()),
                     'write_blocked':self.blocked or self.serial_blocked or self.journal.blocked(),
                     'write_armed':self.write_session is not None}
            if self.c and self.c['mode']=='mango':
                state['transport'] = self.c['transport']
            if state.get('mango_ha') and state.get('status')=='live':
                now = time.time()
                state['rows'] = ha_current_rows(state['rows'],now)
                inputs = ha_diagnostic_inputs(state['rows'],now)
                cop = self.recorder.prefs.get('cop_source')
                if cop:
                    for meter in self.inventory.rows(now,{cop}):
                        if meter['value'] is not None and meter['unit'] in ('W','kW'):
                            inputs = [r for r in inputs if r['key']!='mango_grid_input_kw']
                            inputs.append(dict(meter,key='mango_grid_input_kw',unit='kW',
                                               value=meter['value']/1000 if meter['unit']=='W' else meter['value']))
                state['mango_diagnostics'] = mirror.diagnostics(inputs)
            if state.get('transport') == 'mirror' and 'snapshot_fresh' in state:
                now = time.time()
                fresh = state['snapshot_fresh'] and mirror.valid_age(
                    state.get('snapshot_at'), now, mirror.SNAPSHOT_AGE)
                state['snapshot_fresh'] = fresh
                if not fresh and state['status'] == 'live':
                    state['status'] = 'stale'
                state['rows'] = mirror.expire_rows(state['rows'], now, snapshot_fresh=fresh)
                state['mango_diagnostics'] = mirror.diagnostics(state['rows'])
            if self.wave is not None:
                wave = self.wave.snapshot()
                state.update(status=wave['status'], waveshare=wave, rows=list(self.wave.rows))
            return state
    def alarm_watchdog(self, stop):
        while not stop.wait(5):
            try:
                with self.lock:
                    current = self.state()
                    session = self.session
                    if not session or not self.c or self.c['mode']=='demo' or self.stop.is_set():
                        continue
                    now = time.time()
                    connection_lost = current.get('status') in ('error','stale')
                    if not connection_lost:
                        continue
                    with closing(database()) as db,db:
                        self.alarms.evaluate(db,session,now,{},connection_lost=True)
            except (OSError,ValueError,sqlite3.Error):
                logging.getLogger('openhvac').exception('Local alarm evaluation failed')

    def _nibe_ready(self):
        if (not self.c or self.c['mode']!='nibe' or self.serial_blocked
                or self.stop.is_set() or self.latest.get('status')!='snapshot'
                or (self.thread and self.thread.is_alive()) or self.journal.blocked()):
            raise ValueError('Writing needs a completed F1355-28 USB snapshot and an idle write engine')

    @contextmanager
    def _nibe_adapter(self):
        with Nibe(self.c) as client:
            yield engineering.NibeCurve(client)

    def arm(self, request):
        with self.io,self.lock:
            self.pending = self.write_session = None
            self._nibe_ready()
            if request.get('authorization') != 'F1355-28 / 9445R7':
                raise ValueError('Confirm write access with the device ID')
            try:
                with self._nibe_adapter() as adapter:
                    self.write_session = (self.session, adapter.device, adapter.identity)
            except Exception:
                self.serial_blocked = True
                self.write_session = None
                raise
            return {'message':'Permission for one change is active'}

    def preview(self, request):
        with self.io,self.lock:
            self._nibe_ready()
            self.pending = None
            if self.write_session is None:
                raise ValueError('Enable write access for this device')
            with self._nibe_adapter() as adapter:
                if self.write_session != (self.session, adapter.device, adapter.identity):
                    self.write_session = None
                    raise ValueError('The USB device ID changed')
                if request.get('restore'):
                    request = self.journal.restoration(request['restore'], adapter)
                plan = engineering.preview(adapter, request)
            self.pending = dict(token=secrets.token_urlsafe(24), expires=time.monotonic()+90,
                                session=self.session, plan=plan)
            public = {key: value for key, value in plan.items() if key != 'device'}
            return dict(token=self.pending['token'], plan=public, expires_seconds=90)

    def apply(self, request):
        with self.io,self.lock:
            self._nibe_ready()
            pending, self.pending = self.pending, None
            armed, self.write_session = self.write_session, None
            if (not pending or not armed or pending['session'] != self.session
                    or pending['expires'] < time.monotonic() or request.get('token') != pending['token']
                    or request.get('confirm') != 'APPLY' or request.get('authorized') is not True):
                raise ValueError('The change confirmation is missing or expired')
            try:
                actual = engineering.apply(self.journal, self._nibe_adapter, pending['plan'], session=self.session)
            except Exception:
                self.serial_blocked = True
                raise
            for index, row_ in enumerate(self.latest['rows']):
                if row_['address']=='47007':
                    self.latest['rows'][index] = dict(row_, value=actual, raw=actual,
                                                       quality='verified_readback', updated=time.time())
            return {'message':'Readback matches', 'actual':actual}

    def parameters(self, request):
        profile, firmware = request.get('profile'), request.get('firmware','')
        if profile not in ('nibe','nibe_tcp','thermia','mango','ouman'):
            raise ValueError('Choose a parameter profile')
        definitions = engineering.catalog(profile, firmware, NIBE, LABELS)
        state = self.state()
        active = state.get('mode') == profile and state.get('status') in ('live', 'snapshot')
        if profile=='thermia':
            active = active and state.get('identity','').startswith('Genesis '+firmware+'.')
        if profile=='nibe_tcp':
            active = active and self.c['model']==firmware
        current = {}
        if active and profile!='mango':
            for item in state['rows']:
                if item['value'] is None or item['quality']=='zero_ambiguous':
                    continue
                address = item['address']
                key = (address.replace('FC','').lstrip('0') if profile=='thermia'
                       else address.removeprefix('FC04/') if profile=='nibe_tcp' else address)
                current[key] = dict(value=item['value'], time=item.get('updated', state.get('time')),
                                    quality=item['quality'])
        if profile=='mango':
            with self.lock:
                if self.parameter_scope is not None:
                    current = self.parameter_values.copy()
                elif active and state.get('transport')=='ha':
                    now = time.time()
                    current = {key: value for key, value in self.ha_parameter_values.items()
                               if -10 <= now - value['time'] <= 300}
        if profile=='thermia' and active:
            current.update({key: value for key, value in self.parameter_values.items() if '/' in key})
        return dict(parameters=definitions, values=current, changes=self.journal.changes(),
                    backups=self.journal.backups(), blocked=self.journal.blocked(), favorites=self.journal.favorites())

    def thermia_parameter(self, request):
        firmware = request.get('firmware')
        if firmware not in ('12','14','17.1') or request.get('authorized') is not True:
            raise ValueError('Choose a documented Genesis map and confirm read permission')
        definitions = engineering.THERMIA['versions'][firmware]
        match = next((point for point in definitions
                      if f'{point[0]}/{point[1]}' == request.get('parameter')), None)
        if match is None:
            raise ValueError('The address is not in the active map')
        fc, address, _, _, _, _, _ = match
        with self.io,self.lock:
            state = self.latest
            if not self.c or self.c['mode']!='thermia' or state.get('status')!='live' or self.stop.is_set():
                raise ValueError('Open the Thermia read connection first')
            with TCP(self.c) as client:
                major, minor, _ = client.read(4,57,3)
                current = f'{major}.{minor}' if major==17 else str(major)
                if current != firmware:
                    raise ValueError('The firmware does not match the chosen register map')
                value = client.read(fc,address)[0]
            key = f'{fc}/{address}'
            self.parameter_values[key] = dict(value=value, time=time.time(), quality='raw')
        return {'message':'Raw register value read'}

    def mango_parameters(self, request):
        if request.get('authorized') is not True:
            raise ValueError('Confirm permission for the Tuya read')
        with self.io:
            with self.lock:
                if (self.c and self.thread and self.thread.is_alive() and
                        (self.c.get('transport')=='modbus' or self.c['mode']=='waveshare')):
                    raise ValueError('Stop direct Modbus or Waveshare before the Tuya read')
                self.tuya_inflight = True
            try:
                host, device_id = request.get('host'), request.get('device_id')
                values = engineering.mango_group(host, device_id, request.get('key'), request.get('group'))
                with self.lock:
                    scope = (host, device_id)
                    if self.parameter_scope != scope:
                        self.parameter_scope, self.parameter_values = scope, {}
                    self.parameter_values.update(values)
            finally:
                with self.lock:
                    self.tuya_inflight = False
            return {'message':f'{len(values)} settings read', 'values':values}

    def save_backup(self, request):
        with self.io,self.lock:
            profile = request.get('profile')
            firmware = request.get('firmware','')
            data = self.parameters(request)
            self.journal.backup(request.get('label'), f'{profile}/{firmware}', data['values'])
        return {'message':'Read values saved locally'}

E=Engine()
OUFLEX=Ouflex(DATA, DATA/'write-audit.jsonl')
EH800TOOL=EH800(DATA)
OUFLEXC=OuflexC(DATA, DATA/'write-audit.jsonl')
EH203TOOL=EH203(DATA)
MANGOCTL=MangoControl(DATA)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def reply(self,status,data,mime='application/json; charset=utf-8',download=None):
        b=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        # Only the dedicated console may be embedded, only by this Studio instance.
        panel = self.path == '/eh203' and status == 200 and mime.startswith('text/html')
        self.send_header('X-Frame-Options','SAMEORIGIN' if panel else 'DENY')
        parents = "'self'" if panel else "'none'"
        scripts = "'self'" if panel else "'self' 'unsafe-inline'"
        self.send_header('Content-Security-Policy',f"default-src 'self'; script-src {scripts}; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors {parents}")
        if download:self.send_header('Content-Disposition',f'attachment; filename="{download}"')
        self.end_headers();self.wfile.write(b)
    def valid(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def do_GET(self):
        if not self.valid():return self.reply(403,{'error':'Forbidden'})
        if self.path=='/':return self.reply(200,(ROOT/'index.html').read_text().replace('__TOKEN__',TOKEN).encode(),'text/html; charset=utf-8')
        if self.path == '/eh203':
            html = (ROOT/'eh203.html').read_text(encoding="utf-8").replace('__TOKEN__', TOKEN)
            return self.reply(200, html.encode(), 'text/html; charset=utf-8')
        if self.path in ('/eh203/panel.css', '/eh203/emergency.css', '/eh203/emergency.js'):
            asset = EH203TOOL.root/'tools'/'eh203_panel'/self.path.split('/')[-1]
            if not asset.is_file():
                return self.reply(404, {'error':'Missing EH-203 panel'})
            mime = 'text/javascript' if asset.suffix == '.js' else 'text/css'
            return self.reply(200, asset.read_bytes(), mime+'; charset=utf-8')
        if self.path == '/tutkimus.html':return self.reply(200,(ROOT/'tutkimus.html').read_bytes(),'text/html; charset=utf-8')
        if self.path in ('/raksense.js','/raksense.css','/engineering.js','/engineering.css','/scada.js','/scada.css','/process.js','/trend.js','/echarts.min.js','/ouflex.js','/ouflex-simple.js','/ouflex-more.js','/ouflex-project.js','/eh800.js','/ouflexc.js','/eh203.js','/eh203.css','/eh203-lcd.js','/mango-control.js','/ouman-image.js'):
            name = self.path[1:]
            mime = 'text/javascript' if name.endswith('.js') else 'text/css'
            if not (ROOT/name).is_file():
                return self.reply(404,{'error':'File missing'})
            return self.reply(200,(ROOT/name).read_bytes(),mime+'; charset=utf-8')
        if self.path=='/ouflex_help.json':
            f=ROOT/'ouflex_help.json'
            if not f.is_file():return self.reply(200,{'help':{},'count':0})
            return self.reply(200,f.read_bytes(),'application/json; charset=utf-8')
        if self.headers.get('X-OpenHVAC-Token')!=TOKEN:return self.reply(403,{'error':'Forbidden'})
        if self.path=='/api/mango/profile':return self.reply(200,{'rows':[measurement(r) for r in MANGO_REGISTERS],'notes':MANGO_PROFILE['notes']})
        if self.path=='/api/state':return self.reply(200,E.state())
        try:
            if self.path=='/api/ports':return self.reply(200,usb_ports())
            if self.path=='/api/profiles':return self.reply(200,profiles(database))
            if self.path=='/api/lan':return self.reply(200,lan_devices())
        except (OSError, sqlite3.Error, subprocess.SubprocessError) as e:
            return self.reply(503,{'error':str(e)})
        if self.path in ('/api/waveshare.csv','/api/waveshare.json'):
            session = E.state()['session']
            with closing(database()) as db:
                records = [json.loads(data) for data, in db.execute(
                    'SELECT data FROM waveshare_events WHERE session=? ORDER BY rowid', (session,))]
            if self.path.endswith('.json'):
                return self.reply(200, records, download='openhvac-waveshare.json')
            columns = ('session','time','event','connection','host','port','peer','direction','tid',
                       'request_tid','unit','fc','address','count','match','provenance','raw','values',
                       'attempt','delay','message')
            out=io.StringIO()
            writer=csv.DictWriter(out,columns,extrasaction='ignore')
            writer.writeheader()
            for record in records:
                if 'values' in record:
                    record['values'] = json.dumps(record['values'])
                writer.writerow(record)
            return self.reply(200,out.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8','openhvac-waveshare.csv')
        if self.path=='/api/session.json':
            with closing(database()) as db:
                records = [json.loads(data) for data, in db.execute(
                    'SELECT data FROM samples WHERE session=? ORDER BY time',(E.session,))]
            return self.reply(200,records,download='openhvac-session.json')
        if self.path=='/api/export':
            out=io.StringIO(); w=csv.writer(out);w.writerow(['session','timestamp','mode','key','value','unit','raw','quality','address'])
            with closing(database()) as db:
                for session,t,data in db.execute('SELECT session,time,data FROM samples WHERE session=? ORDER BY time',(E.session,)):
                    s=json.loads(data)
                    for r in s['rows']:w.writerow([session,datetime.fromtimestamp(t).isoformat(),s['mode'],r['key'],r['value'],r['unit'],r['raw'],r['quality'],r['address']])
            return self.reply(200,out.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8','openhvac-session.csv')
        if self.path=='/api/audit':return self.reply(200,(DATA/'write-audit.jsonl').read_bytes() if (DATA/'write-audit.jsonl').exists() else b'','application/x-ndjson','openhvac-write-audit.jsonl')
        return self.reply(404,{'error':'Not found'})
    def do_POST(self):
        if not self.valid() or self.headers.get('X-OpenHVAC-Token')!=TOKEN or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}':return self.reply(403,{'error':'Forbidden'})
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<=262144:raise ValueError('Invalid request')
            d=json.loads(self.rfile.read(n))
            if self.path=='/api/connect':
                c = config(d)
                E.start(c,ha_token=str(d.get('ha_token') or '').strip() if c['mode']=='mango' and c['transport']=='ha' else None)
                r={'message':'Connection test started'}
            elif self.path=='/api/waveshare/read':
                E.start(config(d),single_read=True)
                r={'message':'Single Modbus read started'}
            elif self.path=='/api/disconnect':E.disconnect();r={'message':'Stop requested'}
            elif self.path=='/api/tcp-check':
                if d.get('authorized') is not True:
                    raise ValueError('Confirm access to the device')
                target = config({'mode':'tcp', 'host':d.get('host',''), 'port':d.get('port'),
                                 'authorized':True})
                r=tcp_check(target['host'], target['port'])
            elif self.path=='/api/connection-check':r=connection_check(config(d))
            elif self.path=='/api/profiles/save':r=profiles(database,'save',d.get('name'),config(d['config'],require_authorization=False))
            elif self.path=='/api/profiles/delete':r=profiles(database,'delete',d.get('name'))
            elif self.path=='/api/workbench':
                with E.lock:
                    current=E.state()
                    r=dict(prefs=E.recorder.prefs,session=E.session,
                           entities=list(E.inventory.rows(time.time())) if current.get('status')=='live' else [],
                           rows=current.get('rows',[]),derived=current.get('mango_diagnostics',[]),
                           recordings=E.recorder.sessions() if d.get('recordings') else [])
            elif self.path=='/api/workbench/save':r=E.recorder.save(d)
            elif self.path=='/api/recording':r=E.recorder.control(E.session,d)
            elif self.path in ('/api/trend','/api/trend.csv'):
                if self.path.endswith('.csv'):
                    return self.reply(200,E.recorder.export(d).encode('utf-8-sig'),
                                      'text/csv; charset=utf-8','trend.csv')
                r=E.recorder.range(d.get('session') or E.session,d.get('from'),d.get('to'),d.get('keys',[]))
                r['findings']=observations(r)
            elif self.path=='/api/replay':r=E.recorder.frame(d['session'],d['time'])
            elif self.path=='/api/alarms':
                if d.get('action')=='save': E.alarms.save(d)
                if d.get('action')=='ack': E.alarms.acknowledge(d.get('id'))
                if d.get('action')=='remove': E.alarms.remove(d.get('id'))
                r=E.alarms.list()
            elif self.path=='/api/pressure':
                state=E.state()
                now=time.time()
                latest=readings(state,now) if state.get('status')=='live' and now-state.get('time',0)<30 else {}
                low=latest.get('hp_low_pressure',latest.get('low_pressure'))
                high=latest.get('hp_high_pressure',latest.get('high_pressure'))
                reference=d.get('reference')
                value=None
                if low and high and low[1]==high[1] and low[1] in ('bar','bar(a)','bar(g)'):
                    if (low[1]=='bar(g)' and reference!='gauge' or low[1]=='bar(a)' and reference!='absolute'):
                        raise ValueError('The reference contradicts the register map')
                    if low[3] is None or high[3] is None or abs(low[3]-high[3])<=30:
                        value=pressure_ratio(low[0],high[0],reference,d.get('ambient'))
                r={'value':value,'reason':'Needs accepted pressures, a pressure reference and measured atmospheric pressure for gauge pressure'}
            elif self.path=='/api/thermodynamics':r=state_points(d)
            elif self.path=='/api/ai/settings':r=E.ai.settings(d)
            elif self.path=='/api/ai/analyze':r=E.ai.analyze(d)
            elif self.path=='/api/ai/history':r=E.ai.history()
            elif self.path=='/api/parameters':r=E.parameters(d)
            elif self.path=='/api/parameter-favorite':r={'favorites':E.journal.favorites(d.get('key'),d.get('favorite'))}
            elif self.path=='/api/parameter-arm':r=E.arm(d)
            elif self.path=='/api/parameter-backup':r=E.save_backup(d)
            elif self.path=='/api/service-history':
                if d: E.service_history.save(E.session,d)
                r=E.service_history.list(E.session)
            elif self.path=='/api/thermia-parameter':r=E.thermia_parameter(d)
            elif self.path=='/api/tuya-group':r=E.mango_parameters(d)
            elif self.path=='/api/thermia-simulate':r=simulate_thermia(d)
            elif self.path=='/api/preview':r=E.preview(d)
            elif self.path=='/api/apply':r=E.apply(d)
            elif self.path.startswith('/api/ouflex/'):r=OUFLEX.handle(self.path[len('/api/ouflex/'):],d)
            elif self.path.startswith('/api/eh800/'):r=EH800TOOL.handle(self.path[len('/api/eh800/'):],d)
            elif self.path.startswith('/api/ouflexc/'):r=OUFLEXC.handle(self.path[len('/api/ouflexc/'):],d)
            elif self.path.startswith('/api/eh203/'):r=EH203TOOL.handle(self.path[len('/api/eh203/'):],d)
            elif self.path.startswith('/api/mango-control/'):r=MANGOCTL.handle(self.path[len('/api/mango-control/'):],d)
            else:return self.reply(404,{'error':'Not found'})
            return self.reply(200,r)
        except Exception as e:return self.reply(400,{'error':str(e)})

class LocalServer(ThreadingHTTPServer):
    # WebKit requests both stylesheets and scripts concurrently on first open.
    request_queue_size = 32
    # Finish any active device transaction before stopping the process.
    daemon_threads = False

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


def main():
    log_path = DATA / 'service.log'
    with os.fdopen(os.open(log_path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), 'a'):
        pass
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        handlers=[RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=2),
                  logging.StreamHandler()],
    )
    logging.getLogger('openhvac').info('Python %s (%s), service %s', sys.version.split()[0], sys.executable, ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--watch-parent', action='store_true')
    args = parser.parse_args()
    with LocalServer(('127.0.0.1', args.port), Handler) as server:
        def stop(*_):
            # shutdown must run on a different thread from serve_forever.
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        if args.watch_parent:
            def watch_parent():
                sys.stdin.buffer.read(1)
                stop()
            threading.Thread(target=watch_parent, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_port}/'
        print('Open HVAC Service Pro:', url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        watchdog_stop=threading.Event()
        threading.Thread(target=E.alarm_watchdog,args=(watchdog_stop,),daemon=True).start()
        try:
            server.serve_forever()
        finally:
            # Stop polling first. A request accepted just before shutdown may
            # still be running, so drain handlers and stop the engine again.
            watchdog_stop.set()
            E.stop.set()
            server.server_close()
            E.disconnect()
            EH203TOOL.stop_child()
            if E.thread:
                E.thread.join()


if __name__=='__main__':main()
