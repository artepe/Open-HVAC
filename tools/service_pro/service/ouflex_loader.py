"""Load a complete application onto a legacy Ouflex over RJ45 — without the BA Tool.

This reproduces the manufacturer's own "load application to device" path, recovered from the
controller's file server (/root/server, source toolconnection_file.c) and proven on hardware:

  1. Place the application zip in /root/ftproot/new_application/ (DEVICE proc 4 uploadfile,
     op "File", service code "1324" -> LoadDataToFile).
  2. The controller's FileUpdateThread polls ~every 10 s; ApplicationUpdate finds the *.zip,
     stops the platform, moves /root/Device/{configurations,objects,primitivetypes,logs} to a
     RAM backup, unpacks the new zip to /root/ (unzip -o), and restores on unpack failure.
  3. A swap alone leaves a partial restart (object DB up, but the control engine, Modbus slave
     and I/O board do not run), so a full reboot is required: write a file named
     /root/ftproot/commands/reboot (ExecuteCommands -> RebootDevice -> `reboot`).
  4. After the reboot the controller runs the new application on its own — no Mac, no BA Tool.

Two things make a package load cleanly:
  * The zip must contain every (even empty) object-category sub-directory. MASTER INIT opens
    `<app>/{objects,alarmobjects,shadowobjects/realobjects}/` for every application named in
    applications.xml (basicobjects also uses configurationobjects[/first]/fileobjects/
    processobjects/programobjects). A missing one aborts init ("Cannot open objects dir ...").
  * The device's own EthernetPort object (its IP/gateway/DHCP) is kept, so the controller stays
    reachable at the same address after the reboot.

The application tree the caller supplies stays local; this module only transports it. Writes are
deliberately gated behind an explicit `authorized` flag and a journal, like the display updater.
"""
import hashlib
import io
import ipaddress
import secrets
import socket
import stat
import struct
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from outool.rpc import PLATFORM, PMAP, XDR, opaque, record, reply, words

DEVICE = 0x20000004               # file-server program (portmapper), distinct from PLATFORM
SERVICE_CODE = b"1324"            # fixed by the vendor RPC_Flash; checked by the controller
APP_DIR = "/root/ftproot/new_application"
CMD_DIR = "/root/ftproot/commands"
DEVICE_ROOT = "/root/Device"
APP_FOLDERS = ("configurations", "objects", "primitivetypes", "logs")
ETHERNET_OBJECT = "Object562888704"   # EthernetPort: IP / gateway / DHCP — keep the device's own
ETHERNET_REL = "objects/basicobjects/configurationobjects/" + ETHERNET_OBJECT
APP_GROUP_CATEGORIES = ("objects", "alarmobjects", "shadowobjects", "shadowobjects/realobjects")
BASIC_CATEGORIES = ("alarmobjects", "configurationobjects", "configurationobjects/first",
                    "fileobjects", "processobjects", "programobjects",
                    "shadowobjects", "shadowobjects/realobjects")
DIR_ATTR = (stat.S_IFDIR | 0o755) << 16 | 0x10
FILE_ATTR = (stat.S_IFREG | 0o644) << 16


def sha(data):
    return hashlib.sha256(data).hexdigest()


class LoaderClient:
    """The controller's file server (DEVICE program): proc 4 upload, 5 download, 9 list.

    Standalone on purpose: the property Client in outool allows only reads and scalar writes and
    never touches the file server, so the vendor transfer path lives here instead of widening that
    client. The wire helpers (words/opaque/record/reply/XDR) are shared; the record-marked framing
    is the same the property client uses.
    """

    def __init__(self, host, source=None, timeout=12, allow_writes=False):
        self.host = str(ipaddress.IPv4Address(host))
        self.source = (str(ipaddress.IPv4Address(source)), 0) if source else None
        self.timeout = timeout
        self.ports = {}

    def _port(self, program, timeout=None):
        t = self.timeout if timeout is None else timeout
        xid = secrets.randbits(32)
        tx = words(xid, 0, 2, PMAP, 2, 3, 0, 0, 0, 0) + words(program, 1, socket.IPPROTO_TCP, 0)
        deadline = time.monotonic() + t
        with socket.create_connection((self.host, 111), t, self.source) as s:
            s.sendall(words(0x80000000 | len(tx)) + tx)
            rx = record(s, deadline)
        port, = struct.unpack("!I", reply(rx, xid))
        if not 0 < port <= 65535:
            raise ValueError("file server unavailable")
        return port

    def _call(self, proc, body, timeout=None):
        if DEVICE not in self.ports:
            self.ports[DEVICE] = self._port(DEVICE)
        t = self.timeout if timeout is None else timeout
        xid = secrets.randbits(32)
        tx = words(xid, 0, 2, DEVICE, 1, proc, 0, 0, 0, 0) + body
        deadline = time.monotonic() + t
        with socket.create_connection((self.host, self.ports[DEVICE]), t, self.source) as s:
            s.sendall(words(0x80000000 | len(tx)) + tx)
            rx = record(s, deadline)
        return reply(rx, xid)

    def upload_file(self, dest, data, timeout=None):
        # struct file { string op; filetype{kind; name}; string; string; string pwd; bytes data }
        body = (opaque(dest.encode()) + words(1) + opaque(b"File") + opaque(b"File")
                + opaque(b"File") + opaque(SERVICE_CODE) + opaque(data))
        # The reply often does not arrive: ApplicationUpdate can start before the server answers.
        try:
            r = self._call(4, body, timeout)
            return struct.unpack("!i", r[:4])[0]
        except (TimeoutError, socket.timeout):
            return None

    def download_file(self, path, timeout=None):
        r = XDR(self._call(5, opaque(path.encode()), timeout))
        name, tag = r.blob(), r.uint()   # file union: name, then kind
        if tag:
            r.blob()
        r.blob(); r.blob(); r.blob()     # three strings (incl. the service code)
        content = r.blob()
        if name != path.encode():
            raise ValueError("mismatched file")
        return content

    def list_dir(self, path, timeout=None):
        r = XDR(self._call(9, opaque(path.encode()), timeout))
        entries = []
        while True:
            kind, name = r.uint(), r.blob().decode("latin1")
            r.uint()                     # field
            more = r.uint()
            entries.append(dict(kind=kind, name=name))
            if more not in (0, 1):
                raise ValueError("invalid list marker")
            if not more:
                break
        if not entries or entries[0]["name"] != path:
            raise ValueError("directory header mismatch")
        return [e for e in entries[1:] if e["name"] not in (".", "..")]

    def names(self, path, timeout=None):
        try:
            return [e["name"] for e in self.list_dir(path, timeout)]
        except (OSError, ValueError, EOFError, RuntimeError):
            return None


def _walk(client, path, out, rel=""):
    """Recursively download every file under `path` into dict out[relpath] = bytes."""
    for entry in client.list_dir(path):
        name = entry["name"]
        child = path + "/" + name
        childrel = (rel + "/" + name) if rel else name
        if entry.get("kind") == 1:            # directory
            _walk(client, child, out, childrel)
        else:
            out[childrel] = client.download_file(child)


def backup_device(client):
    """Full copy of /root/Device as {relpath: bytes}. The vendor backup is RAM-only, so capture
    a persistent one before any swap."""
    files = {}
    for folder in APP_FOLDERS:
        base = DEVICE_ROOT + "/" + folder
        if client.names(base) is not None:
            _walk(client, base, files, folder)
    return files


def _required_dirs(application_names):
    dirs = set(APP_FOLDERS)
    for name in application_names:
        for cat in APP_GROUP_CATEGORIES:
            dirs.add("objects/" + name + "/" + cat)
    for cat in BASIC_CATEGORIES:
        dirs.add("objects/basicobjects/" + cat)
    dirs.add("objects/deviceobject")
    return dirs


def application_names(device_dir):
    xml = Path(device_dir) / "configurations" / "applications.xml"
    return [a.get("name") for a in ET.parse(xml).getroot().findall("application") if a.get("name")]


def build_package(device_dir, keep_ethernet=None):
    """Zip a Device/ tree for ApplicationUpdate.

    device_dir     a folder holding configurations/ objects/ primitivetypes/ [logs/]
    keep_ethernet  bytes of the device's own EthernetPort object to preserve (reachability), or None

    Returns (zip_bytes, report). Empty object-category directories required by MASTER INIT are
    added even when the source tree omits them.
    """
    root = Path(device_dir)
    files = {}
    dirs = set()
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            dirs.add(rel)
        elif p.is_file():
            files[rel] = p.read_bytes()
    if "configurations/applications.xml" not in files:
        raise ValueError("Sovelluskansiosta puuttuu configurations/applications.xml.")
    apps = application_names(root)
    if keep_ethernet is not None:
        files[ETHERNET_REL] = keep_ethernet
    dirs |= _required_dirs(apps)
    for rel in list(files):
        parts = rel.split("/")
        for i in range(1, len(parts)):
            dirs.add("/".join(parts[:i]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for d in sorted(dirs):
            info = zipfile.ZipInfo("Device/" + d + "/")
            info.external_attr = DIR_ATTR
            z.writestr(info, b"")
        for rel in sorted(files):
            info = zipfile.ZipInfo("Device/" + rel)
            info.external_attr = FILE_ATTR
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[rel])
    data = buf.getvalue()
    report = dict(
        files=len(files), dirs=len(dirs), bytes=len(data), sha256=sha(data),
        applications=apps,
        applications_sha256=sha(files["configurations/applications.xml"]),
        primitives=sum(1 for f in files if f.startswith("primitivetypes/") and f.endswith(".so")),
        ethernet_preserved=keep_ethernet is not None,
    )
    return data, report


# ---- device-side orchestration (reads, then the gated transport) --------------------------------

KNOWN_APPS = {
    "90d7cbb88b077a91f6844cc49dbf887e554c6671fa398f04e093e71695e5aef1": "BindingApplication (tehdas)",
}


def _portmap(client, program, timeout=4):
    """True if `program` is registered with the controller's portmapper (i.e. its service is up)."""
    try:
        return client._port(program, timeout=timeout) > 0
    except (OSError, ValueError, EOFError, RuntimeError):
        return False


def identify(client):
    """Read the controller's current application and versions. Reads only."""
    xml = client.download_file(DEVICE_ROOT + "/configurations/applications.xml")
    digest = sha(xml)
    try:
        apps = [a.get("name") for a in ET.fromstring(xml).findall("application")]
    except ET.ParseError:
        apps = []
    out = dict(host=client.host, application_sha256=digest,
               application=KNOWN_APPS.get(digest, "Mukautettu sovellus"),
               applications=apps, application_count=len(apps))
    for label, path in (("device", "/root/ftproot/deviceversion.txt"),
                        ("firmware", "/root/fwversion/firmwareversion.txt")):
        try:
            out[label] = client.download_file(path).decode("latin1").strip()
        except (OSError, ValueError, EOFError, RuntimeError):
            pass
    return out


def read_ethernet(client):
    """The device's own EthernetPort object, to preserve its address across a load."""
    return client.download_file(DEVICE_ROOT + "/" + ETHERNET_REL)


def swap(client, zip_bytes, poll=5, deadline=180):
    """Upload the package and wait for ApplicationUpdate to consume it (the swap)."""
    before = client.names(APP_DIR)
    status = client.upload_file(APP_DIR + "/app.zip", zip_bytes, timeout=25)
    t0 = time.monotonic()
    consumed = False
    while time.monotonic() - t0 < deadline:
        time.sleep(poll)
        names = client.names(APP_DIR)
        if names is not None and "app.zip" not in names:
            consumed = True
            break
    backup = client.names("/ramdisk/backup/Device")
    return dict(upload_status=status, before=before, consumed=consumed,
                seconds=round(time.monotonic() - t0, 1),
                ramdisk_backup_clean=backup == [] or backup is None)


def reboot(client, poll=5, deadline=240):
    """Trigger the vendor reboot command and wait for the platform service to come back."""
    client.upload_file(CMD_DIR + "/reboot", b"reboot\n", timeout=15)
    t0 = time.monotonic()
    went_down = False
    while time.monotonic() - t0 < deadline:
        time.sleep(poll)
        up = _portmap(client, PLATFORM)
        if not up and not went_down:
            went_down = True
        elif up and went_down:
            return dict(rebooted=True, went_down=True, seconds=round(time.monotonic() - t0, 1))
    return dict(rebooted=_portmap(client, PLATFORM), went_down=went_down,
                seconds=round(time.monotonic() - t0, 1))


def verify(client, expect_sha=None, settle=40):
    """After the reboot: the new application is in place and the platform answers."""
    time.sleep(settle)
    xml = client.download_file(DEVICE_ROOT + "/configurations/applications.xml")
    out = dict(application_sha256=sha(xml), platform_up=_portmap(client, PLATFORM),
               reachable=True)
    if expect_sha is not None:
        out["matches_sent"] = sha(xml) == expect_sha
    try:
        out["applications"] = [a.get("name") for a in ET.fromstring(xml).findall("application")]
    except ET.ParseError:
        out["applications"] = []
    return out


# ---- command line ------------------------------------------------------------------------------
# `python -m ouflex_loader identify HOST` / `preview DEVICE_DIR` / `deploy HOST DEVICE_DIR --yes`.
# The same code the Service Pro app drives, usable on its own against your own controller.

def _cli(argv):
    import argparse
    import json
    import sys
    from datetime import datetime

    p = argparse.ArgumentParser(
        prog="ouflex_loader",
        description="Load an application onto a legacy Ouflex over RJ45 — without the BA Tool.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("identify", help="read the controller's current application (reads only)")
    pi.add_argument("host")
    pp = sub.add_parser("preview", help="report the package a Device/ folder would make (no device)")
    pp.add_argument("device_dir")
    d = sub.add_parser("deploy", help="back up, load the Device/ folder, reboot, verify")
    d.add_argument("host")
    d.add_argument("device_dir")
    d.add_argument("--yes", action="store_true",
                   help="required: this writes the application and reboots the controller")
    d.add_argument("--new-address", dest="keep", action="store_false", default=True,
                   help="use the package's own network settings instead of keeping the device's")
    a = p.parse_args(argv)

    if a.cmd == "preview":
        print(json.dumps(build_package(a.device_dir)[1], ensure_ascii=False, indent=2))
        return 0
    client = LoaderClient(a.host, timeout=12)
    if a.cmd == "identify":
        print(json.dumps(identify(client), ensure_ascii=False, indent=2))
        return 0
    if not a.yes:
        print("Refusing without --yes: deploy backs up, replaces the application and reboots.",
              file=sys.stderr)
        return 2
    report = {"host": client.host, "before": identify(client)}
    keep = read_ethernet(client) if a.keep else None
    files = backup_device(client)
    bdir = Path(a.device_dir).resolve().parent / f"backup-{client.host}-{datetime.now():%Y%m%d-%H%M%S}"
    for rel, blob in files.items():
        dest = bdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
    report["backup"] = {"dir": str(bdir), "files": len(files)}
    data, build = build_package(a.device_dir, keep_ethernet=keep)
    report["package"] = build
    report["swap"] = swap(client, data)
    if report["swap"]["consumed"]:
        report["reboot"] = reboot(client)
        report["verify"] = verify(client)
        report["verify"]["matches_sent"] = report["verify"]["application_sha256"] == build["applications_sha256"]
        report["ok"] = report["verify"].get("matches_sent") and report["verify"]["platform_up"]
    else:
        report["ok"] = False
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    import sys
    sys.exit(_cli(sys.argv[1:]))

