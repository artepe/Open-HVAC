"""Ouman S203 16M (Ouflex C 5.1.x) Mini USB service console.

  snapshot MAP OUT.json        read every mapped point (GETVALUESTRUCT), read-only
  write OBJ PROP VALUE --expect ORIGINAL
                               one guarded SETVALUE: readback, restore the original in
                               `finally`, verify. The controller rejects out-of-range values.

Only GETVALUE, GETVALUESTRUCT, SETVALUE and SETVALUESTRUCT are ever sent. File, format,
boot, key and firmware commands are refused before a byte is written.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone

VID, PID = 0x2764, 0x1770
MODEL, APP = "S203", "3.0.10"
READ = [re.compile(r"^GETVALUE(STRUCT)? \d{1,5} \d{1,5}$")]
WRITE = [re.compile(r"^SETVALUE \d{1,5} \d{1,5} -?\d{1,6}(\.\d{1,3})?$"),
         re.compile(r"^SETVALUESTRUCT \d{1,5} \d{1,5} \d{1,3}#\d#-?\d{1,6}(\.\d{1,3})?#$")]
ANSWER = re.compile(r"^(\d+) (\d+):(\d+)#(-?\d+)#(.*)$")


def parse(text):
    """'459 85:8#0#4.000#' -> dict; strings keep their {size#len#text} payload."""
    m = ANSWER.match(text.strip())
    if not m:
        return None
    val = m[5]
    if not val.startswith("{"):
        val = val.rstrip("#")
    return {"object": int(m[1]), "property": int(m[2]), "type": int(m[3]), "flag": int(m[4]), "value": val}


def allowed(cmd, write=False):
    return any(r.fullmatch(cmd) for r in READ) or (write and any(r.fullmatch(cmd) for r in WRITE))


class Console:
    def __init__(self, port, log=None, write=False, gap=0.03):
        self.port, self.log, self.write_enabled, self.gap = port, log, write, gap

    @classmethod
    def open(cls, log=None, write=False):
        import serial
        from serial.tools import list_ports
        hits = [p.device for p in list_ports.comports()
                if (p.vid, p.pid) == (VID, PID) and p.device.startswith("/dev/cu.")]
        if len(hits) != 1:
            raise SystemExit("expected one %04X:%04X port, found %r" % (VID, PID, hits))
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.exclusive = hits[0], 115200, 0.05, True
        s.dtr, s.rts = True, False
        s.open()
        time.sleep(0.3)
        s.reset_input_buffer()
        return cls(s, log, write)

    def _emit(self, **kw):
        if self.log:
            kw = {"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **kw}
            self.log.write(json.dumps(kw, ensure_ascii=False) + "\n")
            self.log.flush()

    def cmd(self, c, timeout=3.0):
        if not allowed(c, self.write_enabled):
            raise PermissionError("refused: %r" % c)
        self.port.reset_input_buffer()
        self.port.write((c + "\r").encode("ascii"))
        self._emit(event="tx", cmd=c)
        t, got = time.monotonic(), b""
        while time.monotonic() - t < timeout and not got.endswith(b"\n"):
            got += self.port.read(4096)
        text = got.decode("cp1252", "replace").strip()
        self._emit(event="rx", cmd=c, text=text)
        time.sleep(self.gap)
        return text

    def get(self, obj, prop):
        return parse(self.cmd("GETVALUESTRUCT %d %d" % (obj, prop)))

    def identify(self):
        desc, app = self.cmd("GETVALUE 1 28"), self.cmd("GETVALUE 1 12")
        if not desc.startswith(MODEL) or app != APP:
            raise SystemExit("unexpected controller %r %r" % (desc, app))
        return desc, app

    def guarded_write(self, obj, prop, value, expect, hold=3, out=print):
        before = self.get(obj, prop)
        if before is None:
            raise SystemExit("cannot read %d/%d" % (obj, prop))
        orig = before["value"]
        if float(orig) != float(expect):
            raise SystemExit("original %s != expected %s, nothing written" % (orig, expect))
        result = {"before": orig}
        try:
            result["set"] = self.cmd("SETVALUE %d %d %s" % (obj, prop, value))
            result["readback"] = [self.get(obj, prop)["value"] for _ in range(hold) if not time.sleep(1)]
        finally:
            result["restore"] = self.cmd("SETVALUE %d %d %s" % (obj, prop, orig))
            result["after"] = (self.get(obj, prop) or {}).get("value")
            result["restored"] = result["after"] == orig
            out(result)
        return result


def snapshot(con, points):
    rows = []
    for p in points:
        v = con.get(p["object"], p["property"])
        rows.append({"object": p["object"], "property": p["property"], "name": p["name"],
                     "value": v["value"] if v else None, "type": v["type"] if v else None})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="mode", required=True)
    s = sp.add_parser("snapshot"); s.add_argument("map"); s.add_argument("out")
    w = sp.add_parser("write"); w.add_argument("obj", type=int); w.add_argument("prop", type=int)
    w.add_argument("value"); w.add_argument("--expect", required=True); w.add_argument("--hold", type=int, default=3)
    for x in (s, w):
        x.add_argument("--log")
    a = ap.parse_args(argv)
    log = open(a.log, "a", encoding="utf-8") if a.log else None
    con = Console.open(log, write=a.mode == "write")
    try:
        desc, app = con.identify()
        if a.mode == "snapshot":
            pts = json.load(open(a.map, encoding="utf-8"))["points"]
            rows = snapshot(con, pts)
            json.dump({"model": desc, "app": app, "points": rows}, open(a.out, "w"), ensure_ascii=False, indent=1)
            print(len(rows), "points,", sum(r["value"] is None for r in rows), "errors")
        else:
            r = con.guarded_write(a.obj, a.prop, a.value, a.expect, a.hold)
            sys.exit(0 if r["restored"] else 2)
    finally:
        con.port.close()


if __name__ == "__main__":
    main()
