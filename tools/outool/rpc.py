"""Ouflex RPC property client. Writes are enabled unless allow_writes=False."""
import ipaddress
import math
import secrets
import socket
import struct
import time

PLATFORM, PMAP = 0x2000000B, 100000
LIMIT = 4 * 1024 * 1024


def words(*values):
    return struct.pack(f"!{len(values)}I", *values)


def opaque(data):
    return words(len(data)) + data + bytes(-len(data) % 4)


class XDR:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, n):
        i = self.pos
        if n < 0 or i + n > len(self.data):
            raise ValueError("truncated XDR")
        self.pos += n
        return self.data[i:self.pos]

    def uint(self):
        return int.from_bytes(self.take(4), "big")

    def blob(self):
        n = self.uint()
        value = self.take(n)
        self.take(-n % 4)
        return value

    def done(self):
        if self.pos != len(self.data):
            raise ValueError("unexpected extra fields")


def reply(data, xid):
    r = XDR(data)
    if r.take(12) != words(xid, 1, 0):
        raise ValueError("mismatched transaction or RPC rejection")
    r.uint()
    r.blob()
    status = r.uint()
    if status:
        raise ValueError(f"RPC error {status}")
    return data[r.pos:]


def record(sock, deadline):
    def exact(n):
        buf = bytearray()
        while len(buf) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("RPC deadline")
            sock.settimeout(left)
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("short RPC record")
            buf.extend(chunk)
        return buf

    result = bytearray()
    for _ in range(4096):
        marker = int.from_bytes(exact(4), "big")
        n = marker & 0x7fffffff
        if n > LIMIT - len(result):
            raise ValueError("oversized RPC reply")
        result.extend(exact(n))
        if marker >> 31:
            return bytes(result)
    raise ValueError("fragment limit")


def property_value(data):
    r = XDR(data)
    if r.take(8) != words(1, 1):
        raise LookupError("property unavailable")
    dtype = r.uint()
    if dtype == 10:
        if len(data) == 12:
            return dtype, ""
        # Controller replies carry a buffer of actual + 4 bytes; only the first `actual`
        # bytes are text, the rest is uninitialised memory and must never be kept.
        raw, actual = r.blob(), r.uint()
        if actual > len(raw):
            raise ValueError("bad string length")
        raw = raw[:actual]
        if b"\0" in raw:
            # Writing this text back would store a NUL, which corrupts the object file on the next save.
            raise ValueError("NUL inside stored text, object file at risk")
        try:
            value = raw.decode("utf8")
        except UnicodeDecodeError:
            value = raw.decode("latin1")
    elif dtype in (8, 9):
        fmt = "!f" if dtype == 8 else "!d"
        value, = struct.unpack(fmt, r.take(struct.calcsize(fmt)))
        if not math.isfinite(value):
            raise ValueError("non-finite reading")
    elif dtype == 1:
        raw = r.uint()
        if raw > 1:
            raise ValueError("Invalid boolean")
        value = bool(raw)
    elif dtype in (5, 6, 7):
        value, = struct.unpack("!i", r.take(4))
    elif dtype in (2, 3, 4, 29):
        value = r.uint()
    else:
        raise ValueError(f"unsupported type {dtype}")
    if r.uint():
        raise ValueError("compound property")
    r.done()
    return dtype, value


class Client:
    def __init__(self, host, source=None, timeout=6, trace=None, allow_writes=True):
        self.allow_writes = allow_writes is True
        self.host = str(ipaddress.IPv4Address(host))
        self.source = (str(ipaddress.IPv4Address(source)), 0) if source else None
        self.timeout, self.trace, self.ports = timeout, trace, {}

    def _call(self, program, proc, body):
        allowed = {(PMAP, 3), (PLATFORM, 4)}
        if self.allow_writes:
            allowed.add((PLATFORM, 5))
        if (program, proc) not in allowed:
            raise ValueError("not a supported call")
        if program != PMAP and program not in self.ports:
            self.port(program)
        port = 111 if program == PMAP else self.ports[program]
        xid = secrets.randbits(32)
        version = 2 if program == PMAP else 1
        tx = words(xid, 0, 2, program, version, proc, 0, 0, 0, 0) + body
        deadline = time.monotonic() + self.timeout
        with socket.create_connection((self.host, port), self.timeout, self.source) as s:
            s.sendall(words(0x80000000 | len(tx)) + tx)
            rx = record(s, deadline)
        if self.trace:
            self.trace(port, tx, rx)
        return reply(rx, xid)

    def port(self, program):
        if program != PLATFORM:
            raise ValueError("unsupported service")
        data = self._call(PMAP, 3, words(program, 1, socket.IPPROTO_TCP, 0))
        port, = struct.unpack("!I", data)
        if not 0 < port <= 65535:
            raise ValueError("service unavailable")
        self.ports[program] = port
        return port

    def discover(self):
        return {"platform": self.port(PLATFORM)}

    def read(self, obj, prop, index=0xffffffff):
        return property_value(self._call(PLATFORM, 4, words(obj, prop, index, 0, 0)))

    def write(self, obj, prop, dtype, value, *, expected, minimum=None, maximum=None,
              index=0xffffffff):
        """Change one scalar setting and verify the wire value. Never retry."""
        from .parameters import encode
        if not self.allow_writes:
            raise PermissionError("RPC writes are disabled")
        if type(dtype) is not int:
            raise ValueError("Integer type code required")
        encoded = encode(dtype, value)
        previous = encode(dtype, expected)
        if dtype in (1, 10):
            if minimum is not None or maximum is not None:
                raise ValueError("Numeric limits do not apply")
        else:
            if not all(type(v) in (int, float) and math.isfinite(v)
                       for v in (minimum, maximum)):
                raise ValueError("Finite numeric limits required")
            target = struct.unpack("!f", encoded)[0] if dtype == 8 else value
            if not (minimum <= value <= maximum and minimum <= target <= maximum):
                raise ValueError("Requested or encoded value outside supplied limits")
        old_type, old = self.read(obj, prop, index)
        if old_type != dtype or encode(dtype, old) != previous:
            raise ValueError("Property type or current value changed")
        if encode(dtype, old) == encoded:
            return old
        body = words(obj, prop, index, 0, 16, 0, 0, 1, dtype) + encoded + words(0)
        if self._call(PLATFORM, 5, body) != words(0):
            raise RuntimeError("Write not acknowledged. Check device state")
        actual_type, actual = self.read(obj, prop, index)
        if actual_type != dtype or encode(dtype, actual) != encoded:
            raise RuntimeError("Readback mismatch. Check device state")
        return actual
