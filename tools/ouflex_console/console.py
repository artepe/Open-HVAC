"""Ouflex serial console diagnostics: detection, passive boot log capture and analysis.

  detect              compare USB devices and serial ports before and after plugging a cable
  listen PORT         record the console without sending anything
  analyze LOG         report what a boot log shows, separate from what is inferred
  inspect PORT        fixed read-only commands on a shell that is already logged in

`listen` opens the port O_RDONLY, so the operating system refuses any transmit attempt.
A single received byte can stop the U-Boot autoboot, therefore the controller's RX line
should also be left unconnected while a boot is recorded.

`inspect` is the only command that transmits. It never sends credentials, stops at a login or
U-Boot prompt, and sends only the commands in COMMANDS.
"""
import argparse
import errno
import fcntl
import glob
import hashlib
import json
import os
import plistlib
import re
import select
import struct
import subprocess
import sys
import termios
import time
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_OUT = Path.home() / "Documents" / "OpenHVAC-Ouflex-console"
BRIDGES = {0x0403: "FTDI", 0x067B: "Prolific", 0x10C4: "Silicon Labs", 0x1A86: "WCH"}
OUMAN = {(0x2764, 0x1770): "Ouflex C text service console (C203/S203), not a Linux console",
         (0xEB03, 0x0920): "Ouman EH-800 service port, not a Linux console"}

# Boot output, including a bare autoboot countdown ("\\b\\b\\b 2") without its text.
BOOTING = re.compile(r"U-Boot|autoboot|\x08 ?\d|Booting|Uncompressing|Linux version|(?:^|[\r\n])=> ?")
UBOOT_PROMPT = re.compile(r"(?:^|[\r\n])(?:U-Boot|Uboot|=)> ?$")
LOGIN_PROMPT = re.compile(r"(?:login|password): ?$", re.I)
SHELL_PROMPT = re.compile(r"(?:^|[\r\n])[^\r\n]{0,60}[#$] $")

# Complete command lines. Nothing here takes input from the user or writes to the controller.
COMMANDS = (
    "cat /proc/version", "cat /proc/cpuinfo", "cat /proc/cmdline", "cat /proc/meminfo",
    "cat /proc/uptime", "cat /proc/mtd", "cat /proc/mounts", "cat /proc/partitions",
    "cat /proc/modules", "cat /proc/interrupts", "cat /proc/devices",
    "cat /proc/tty/drivers", "cat /proc/tty/driver/*", "cat /proc/bus/usb/devices",
    "ps", "df", "ls -l /dev", "ls -l /proc/[0-9]*/fd",
    "cat /proc/net/tcp", "cat /proc/net/udp", "cat /proc/net/dev", "dmesg",
)


class ConsoleError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# --- detection -------------------------------------------------------------

def usb_from_plist(data):
    """Flatten `ioreg -p IOUSB -l -a` output to a list of USB devices."""
    found = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if "idVendor" in node and "idProduct" in node:
                found.append({"vid": node["idVendor"], "pid": node["idProduct"],
                              "product": node.get("USB Product Name", ""),
                              "vendor": node.get("USB Vendor Name", ""),
                              "class": node.get("bDeviceClass"),
                              "location": node.get("locationID")})
            walk(node.get("IORegistryEntryChildren", []))

    if data.strip():
        walk(plistlib.loads(data))
    return found


def snapshot():
    usb = []
    if sys.platform == "darwin":
        result = subprocess.run(["/usr/sbin/ioreg", "-p", "IOUSB", "-l", "-a"],
                                capture_output=True, check=True, timeout=15)
        usb = usb_from_plist(result.stdout)
    patterns = ["/dev/cu.*"] if sys.platform == "darwin" else ["/dev/ttyUSB*", "/dev/ttyACM*"]
    return {"usb": usb, "ports": sorted(p for g in patterns for p in glob.glob(g))}


def difference(before, after):
    def key(device):
        return device["vid"], device["pid"], device["location"]
    old = {key(d) for d in before["usb"]}
    return {"usb": [d for d in after["usb"] if key(d) not in old],
            "ports": [p for p in after["ports"] if p not in before["ports"]]}


def classify(change):
    """Describe a plug event. `observed` is what the host saw, `meaning` is the reading of it."""
    observed = ["USB %04x:%04x class %s %s %s" % (d["vid"], d["pid"], d["class"], d["vendor"],
                                                  d["product"]) for d in change["usb"]]
    observed += ["serial port " + p for p in change["ports"]]
    ids = [(d["vid"], d["pid"]) for d in change["usb"]]
    named = [OUMAN[i] for i in ids if i in OUMAN]
    bridges = [BRIDGES[v] for v, _ in ids if v in BRIDGES]
    if named:
        kind, meaning = "ouman-service", named[0]
    elif bridges:
        kind = "usb-serial-bridge"
        meaning = ("%s USB-serial bridge. If this is your own adapter, it says nothing about the "
                   "controller connector." % bridges[0])
    elif change["ports"]:
        kind, meaning = "serial-port", "A serial port appeared from an unlisted USB device."
    elif change["usb"]:
        kind, meaning = "usb-other", "USB enumeration without a serial port. Check the class and driver."
    else:
        kind = "no-enumeration"
        meaning = ("Nothing enumerated. Possible reasons: charge-only cable, controller unpowered, USB "
                   "device controller without a gadget driver, a USB host port, or a connector that does "
                   "not carry USB. Measure the pins before connecting a UART adapter.")
    return {"kind": kind, "observed": observed, "meaning": meaning}


def detect(wait, out=print):
    before = snapshot()
    out("Baseline: %d USB devices, %d serial ports. Plug in the cable now (%d s)."
        % (len(before["usb"]), len(before["ports"]), wait))
    end = time.monotonic() + wait
    change = {"usb": [], "ports": []}
    while time.monotonic() < end:
        time.sleep(0.5)
        change = difference(before, snapshot())
        if change["usb"] or change["ports"]:
            time.sleep(2)  # the serial driver attaches after enumeration
            change = difference(before, snapshot())
            break
    return {**classify(change), "change": change, "time": now()}


# --- passive capture -------------------------------------------------------

def open_port(path, baud=115200, write=False):
    """Open raw 8N1 without flow control. Read-only unless `write` is set."""
    speed = getattr(termios, "B%d" % baud, None)
    if speed is None:
        raise ConsoleError("unsupported speed %d" % baud)
    fd = os.open(path, (os.O_RDWR if write else os.O_RDONLY) | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, termios.TIOCEXCL)
        attr = termios.tcgetattr(fd)
        cc = attr[6]
        cc[termios.VMIN], cc[termios.VTIME] = 0, 0
        # iflag, oflag and lflag 0: no echo, no XON/XOFF, no translation.
        termios.tcsetattr(fd, termios.TCSANOW,
                          [0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL, 0, speed, speed, cc])
        try:
            fcntl.ioctl(fd, termios.TIOCMBIC, struct.pack("I", termios.TIOCM_DTR | termios.TIOCM_RTS))
        except OSError:
            pass  # ports without modem lines
    except BaseException:
        os.close(fd)
        raise
    return fd


def receive(fd, timeout):
    """Bytes, b'' when nothing came, None when the port has gone."""
    try:
        if not select.select([fd], [], [], timeout)[0]:
            return b""
        return os.read(fd, 4096) or None
    except BlockingIOError:
        return b""
    except OSError as exc:
        if exc.errno in (errno.EIO, errno.ENXIO, errno.EBADF, errno.ENODEV):
            return None
        raise


def new_session(root):
    root = Path(root).expanduser()
    folder = root / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True, mode=0o700)
    return folder


def listen(path, root, baud=115200, seconds=None, echo=None):
    """Record until `seconds` or Ctrl-C. A port that disappears is reopened and the gap noted.

    Writes console.raw (exact bytes), console.jsonl (timed chunks and events) and session.json.
    """
    fd = open_port(path, baud)
    folder = new_session(root)
    digest, total, gaps = hashlib.sha256(), 0, 0
    started, end = now(), None if seconds is None else time.monotonic() + seconds
    stopped = "time"
    with open(folder / "console.raw", "wb") as raw, \
            open(folder / "console.jsonl", "w", encoding="utf-8") as events:
        def event(**kw):
            events.write(json.dumps({"t": now(), **kw}) + "\n")
            events.flush()

        event(event="open", port=path, baud=baud, mode="read-only")
        try:
            while end is None or time.monotonic() < end:
                if fd is None:
                    time.sleep(0.05)
                    try:
                        fd = open_port(path, baud)
                    except OSError:
                        continue
                    event(event="reopened")
                data = receive(fd, 0.2)
                if data is None:
                    os.close(fd)
                    fd, gaps = None, gaps + 1
                    event(event="port-lost")
                elif data:
                    raw.write(data)
                    raw.flush()
                    digest.update(data)
                    total += len(data)
                    event(event="rx", hex=data.hex())
                    if echo:
                        echo(data)
        except KeyboardInterrupt:
            stopped = "user"
        finally:
            if fd is not None:
                os.close(fd)
            event(event="close")
    session = {"started": started, "ended": now(), "stopped_by": stopped, "port": path, "baud": baud,
               "format": "8N1", "transmitted_bytes": 0, "received_bytes": total, "port_gaps": gaps,
               "sha256": digest.hexdigest()}
    (folder / "session.json").write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")
    return folder, session


# --- analysis --------------------------------------------------------------

FACTS = (
    ("bootloader", r"(U-Boot \d[\w.\-]*)"),
    ("dataflash", r"(AT45DB\w+)"),
    ("kernel", r"Linux version (\S+)"),
    ("compiler", r"Linux version .*?\((gcc version [^)]*)\)"),
    ("cpu", r"CPU: (.+?)(?: \[| revision|$)"),
    ("machine", r"Machine: (.+)"),
    ("soc", r"\b(AT91RM9200)\b"),
    ("command_line", r"Kernel command line: (.+)"),
    ("memory", r"Memory: (.+)"),
    ("uart", r"(ttyS\d+ at .+)"),
    ("console", r"console \[(tty\w+)\] enabled"),
    ("partition", r"(0x[0-9a-f]{8,}-0x[0-9a-f]{8,} : \".*\")"),
    ("ubi", r"(UBI(?:FS)?: .+)"),
    ("jffs2", r"(JFFS2 version .+)"),
    ("root", r"(VFS: Mounted root .+)"),
    ("usb", r"((?:usbcore|usb \S+|udc|ohci\S*|pl2303|ftdi_sio|cp210x): .+)"),
    ("network", r"((?:eth0|at91_ether)[: ].+)"),
    ("init", r"((?:init started|Starting|Mounting) .+)"),
)
FACTS = tuple((name, re.compile(pattern)) for name, pattern in FACTS)
REPEATED = {"uart", "partition", "ubi", "usb", "network", "init"}
VERSIONS = {"bootloader", "kernel", "compiler"}
MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
SERIAL = re.compile(r"((?:serial\s*(?:number|no\.?)?|ethaddr|hostname)\s*[:=]\s*)\S+", re.I)


def redact(text):
    return SERIAL.sub(r"\1<redacted>", IPV4.sub("<ip>", MAC.sub("<mac>", text)))


def readable(data):
    if not data:
        return 0.0
    return sum(b in b"\t\r\n\b\x1b" or 32 <= b < 127 for b in data) / len(data)


def analyze(data):
    text = data.decode("latin-1").replace("\r\n", "\n").replace("\r", "\n")
    facts, seen = [], set()
    for number, line in enumerate(text.split("\n"), 1):
        for name, pattern in FACTS:
            match = pattern.search(line)
            if match and (name in REPEATED or name not in seen):
                seen.add(name)
                found = match[1].strip()
                # 2.6.38.8 looks like an IPv4 address, so version fields are not redacted.
                facts.append({"fact": name, "line": number,
                              "value": found if name in VERSIONS else redact(found)})
    value = {}
    for fact in facts:
        value.setdefault(fact["fact"], fact["value"])

    tail = text.rstrip("\n")[-200:]
    if not data:
        state = "silent"
    elif readable(data) < 0.85:
        state = "unreadable"
    elif UBOOT_PROMPT.search(tail):
        state = "u-boot-prompt"
    elif LOGIN_PROMPT.search(tail):
        state = "login-prompt"
    elif SHELL_PROMPT.search(tail):
        state = "shell-prompt"
    else:
        state = "text"

    inferred = []

    def infer(claim, basis):
        inferred.append({"claim": claim, "basis": basis})

    if state == "unreadable":
        infer("Wrong speed, inverted signal levels or noise",
              "only %d %% of the bytes are printable" % round(readable(data) * 100))
    if state == "silent":
        infer("No conclusion about the port", "no bytes received; the controller may simply be idle")
    kernel = value.get("kernel", "")
    ubifs = "UBIFS" in text or "ubifs" in text
    if kernel == "2.6.38.8" and ubifs:
        infer("Ouflex A generation", "kernel 2.6.38.8 with UBIFS matches the Ouflex A 2.13.9 image; the "
                                     "legacy update packages have 2.6.27 or 2.6.38 without UBI")
    elif kernel in ("2.6.27", "2.6.38") and not ubifs:
        infer("Legacy Ouflex generation", "kernel %s without UBIFS matches the legacy update packages" % kernel)
    elif kernel:
        infer("Generation unknown", "kernel %s with%s UBIFS matches no examined image"
              % (kernel, "" if ubifs else "out"))
    if "bootloader" in value and not kernel:
        infer("Boot stopped or recording ended before Linux", "U-Boot banner without a kernel banner")
    if kernel and "bootloader" not in value:
        infer("Recording started after U-Boot", "kernel banner without a U-Boot banner")
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "printable": round(readable(data), 3), "state": state, "observed": facts, "inferred": inferred}


def report(result):
    out = ["# Ouflex console log", "", "%(bytes)d bytes, SHA-256 `%(sha256)s`, final state: %(state)s"
           % result, "", "## Observed", ""]
    out += ["- line %(line)d, %(fact)s: `%(value)s`" % f for f in result["observed"]] or ["Nothing recognized."]
    out += ["", "## Inferred", ""]
    out += ["- %(claim)s (%(basis)s)" % i for i in result["inferred"]] or ["Nothing."]
    return "\n".join(out) + "\n"


# --- authorized read-only shell inspection ----------------------------------

class Shell:
    def __init__(self, fd):
        self.fd = fd

    def _send(self, line):
        if line and line not in COMMANDS:
            raise PermissionError("refused: %r" % line)
        os.write(self.fd, line.encode("ascii") + b"\r")

    def _until(self, done, timeout):
        got, end = b"", time.monotonic() + timeout
        while time.monotonic() < end:
            data = receive(self.fd, 0.1)
            if data is None:
                raise ConsoleError("the port disappeared")
            got += data
            if not data and got and done(got.decode("latin-1")):
                break
        return got.decode("latin-1")

    def attach(self, quiet=10):
        """Watch passively past any boot countdown, then ask for a prompt with one CR."""
        if quiet < 10:
            raise ValueError("the passive check must last at least 10 s")
        if BOOTING.search(self._until(lambda _: False, quiet)):
            raise ConsoleError("the controller is booting; nothing was sent")
        self._send("")
        text = self._until(lambda t: any(p.search(t) for p in (UBOOT_PROMPT, LOGIN_PROMPT, SHELL_PROMPT)), 5)
        if UBOOT_PROMPT.search(text):
            raise ConsoleError("U-Boot prompt; no commands sent")
        if LOGIN_PROMPT.search(text):
            raise ConsoleError("login required; log in with your own authorized account in a terminal "
                               "program, close it and run inspect again")
        if not SHELL_PROMPT.search(text):
            raise ConsoleError("no shell prompt; no commands sent")

    def run(self, command, timeout=20):
        self._send(command)
        text = self._until(SHELL_PROMPT.search, timeout)
        if not SHELL_PROMPT.search(text):
            raise ConsoleError("no prompt after %r; stopped" % command)
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if lines and lines[0].strip().endswith(command):
            lines = lines[1:]
        return "\n".join(lines[:-1])


def inspect(path, root, baud=115200, quiet=10):
    fd = open_port(path, baud, write=True)
    try:
        shell = Shell(fd)
        shell.attach(quiet)
        folder = new_session(root)
        with open(folder / "inspect.jsonl", "w", encoding="utf-8") as out:
            for command in COMMANDS:
                out.write(json.dumps({"t": now(), "command": command, "output": shell.run(command)}) + "\n")
                out.flush()
        return folder
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("detect")
    p.add_argument("--wait", type=int, default=30)
    p = sub.add_parser("listen")
    p.add_argument("port")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--seconds", type=float)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p = sub.add_parser("analyze")
    p.add_argument("log", type=Path)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("inspect")
    p.add_argument("port")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--authorized", action="store_true", required=True,
                   help="you own the controller or have permission, and are already logged in")
    args = parser.parse_args(argv)
    try:
        if args.action == "detect":
            print(json.dumps(detect(args.wait, lambda s: print(s, file=sys.stderr)), indent=2))
        elif args.action == "listen":
            def echo(data):
                sys.stdout.write("".join(c if c in "\n\t" or " " <= c <= "~" else "" for c in data.decode("latin-1")))
                sys.stdout.flush()
            folder, session = listen(args.port, args.out, args.baud, args.seconds, echo)
            result = analyze((folder / "console.raw").read_bytes())
            (folder / "report.md").write_text(report(result), encoding="utf-8")
            print("\n%d bytes, state %s, saved in %s" % (session["received_bytes"], result["state"], folder))
        elif args.action == "analyze":
            result = analyze(args.log.read_bytes())
            print(json.dumps(result, indent=2) if args.json else report(result), end="\n" if args.json else "")
        else:
            print("saved in %s" % inspect(args.port, args.out, args.baud))
    except (ConsoleError, OSError) as exc:
        raise SystemExit("error: %s" % exc)


if __name__ == "__main__":
    main()
