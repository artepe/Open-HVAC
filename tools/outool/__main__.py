"""OpenHVAC OuTool command line.  `python3 -m tools.outool --help` from the repository root.

Reads are always allowed. `write` needs --allow-writes and is EXPERIMENTAL. When
--file is given, it downloads the object file before and after the operation.
"""
import argparse
import hashlib
import json
import sys

from . import objectfile
from .rpc import Client

TYPES = {"text": 10, "u32": 4, "u16": 3, "enum": 29, "float": 8, "s32": 7}


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=1))


def parse_value(kind, text):
    if kind in ("text",):
        return text
    if kind == "float":
        return float(text)
    return int(text, 0)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="outool", description="Legacy Ouflex ONC RPC tool")
    ap.add_argument("--host", required=True, help="controller IPv4 address")
    ap.add_argument("--source", help="local IPv4 to bind, e.g. the USB Ethernet address")
    ap.add_argument("--timeout", type=float, default=6)
    ap.add_argument("--allow-writes", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover", help="resolve device and platform RPC ports")
    p = sub.add_parser("ls", help="list a device directory")
    p.add_argument("path")
    p = sub.add_parser("get", help="download a device file")
    p.add_argument("path")
    p.add_argument("-o", "--output", help="write to file instead of stdout")
    p = sub.add_parser("read", help="read object properties")
    p.add_argument("object", type=int)
    p.add_argument("props", type=int, nargs="+")
    p.add_argument("--index", type=int, default=0xFFFFFFFF)
    p = sub.add_parser("check", help="integrity check of a device object file")
    p.add_argument("path")
    p = sub.add_parser("write", help="EXPERIMENTAL property write")
    p.add_argument("object", type=int)
    p.add_argument("prop", type=int)
    p.add_argument("type", choices=sorted(TYPES))
    p.add_argument("value")
    p.add_argument("--index", type=int, default=0xFFFFFFFF)
    p.add_argument("--file", help="object file path to re-check after the write")
    a = ap.parse_args(argv)

    c = Client(a.host, a.source, a.timeout, allow_writes=a.allow_writes)
    if a.cmd == "discover":
        emit(c.discover())
    elif a.cmd == "ls":
        emit(c.listdir(a.path))
    elif a.cmd == "get":
        data = c.download(a.path)
        if a.output:
            with open(a.output, "xb") as f:
                f.write(data)
            emit(dict(path=a.path, bytes=len(data), sha256=hashlib.sha256(data).hexdigest()))
        else:
            sys.stdout.buffer.write(data)
    elif a.cmd == "read":
        out = {}
        for prop in a.props:
            try:
                out[prop] = c.read(a.object, prop, a.index)
            except (LookupError, ValueError) as e:
                out[prop] = f"error: {e}"
        emit(out)
    elif a.cmd == "check":
        emit(objectfile.diagnose(c.download(a.path)))
    elif a.cmd == "write":
        if not a.allow_writes:
            ap.error("write needs --allow-writes")
        before = c.download(a.file) if a.file else None
        c.write(a.object, a.prop, TYPES[a.type], parse_value(a.type, a.value), a.index)
        result = dict(written=True, readback=c.read(a.object, a.prop, a.index))
        if a.file:
            after = c.download(a.file)
            result.update(file_saved=after != before, file=objectfile.diagnose(after))
        emit(result)


if __name__ == "__main__":
    main()
