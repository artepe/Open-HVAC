"""Send a ready-made application to a legacy Ouflex (platform 1.8.x, programmed with Ouflex Tool).

Experimental, for test controllers only: it replaces the application in the controller's flash.
The steps come from reading the controller's own file server program and from trials on one bench
controller:

  1. The application zip is written to /root/ftproot/new_application/.
  2. An update thread on the controller looks there about every 10 s. It stops the control program,
     moves the application folders of /root/Device to a RAM disk, waits until the zip no longer
     grows and unpacks it to /root/. If that fails, it moves the old folders back.
  3. It starts the control program again. The program's own log tells whether the start succeeded.

The application must already exist as a compiled Device/ folder. Nothing here compiles a project,
and nothing here checks that the control logic does what it should.
See docs/ouman/ouflex/loader/README.md.
"""
import argparse
import hashlib
import io
import ipaddress
import json
import re
import secrets
import socket
import stat
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

from outool.rpc import PMAP, XDR, opaque, record, reply, words

DEVICE = 0x20000004  # the file server's RPC program
SERVICE_CODE = b"1324"  # fixed code the file server expects, as in ouflex_display.py
DEVICE_ROOT = "/root/Device"
APPLICATIONS = DEVICE_ROOT + "/configurations/applications.xml"
PACKAGE = "/root/ftproot/new_application/app.zip"  # the only file written to the controller
UPDATE_LOG = "/root/ftproot/lastupdate.txt"  # the update thread's account of the last exchange
START_LOG = "/root/errordebug.txt"  # begins anew at every start of the control program
STARTED, START_FAILED = b"MASTER INIT SUCCEEDED", b"System initialization failed"
IO_FAILED = b"IO board configure failed"  # repeated for as long as the I/O board cannot be set up

# The folders the controller exchanges and backs up. Anything else in the zip would be unpacked over
# the platform's own files, so nothing else is packed.
APP_FOLDERS = ("configurations", "objects", "primitivetypes", "logs")
# EthernetPort: address, gateway and DHCP. The controller's own object replaces the package's.
ETHERNET = "objects/basicobjects/configurationobjects/Object562888704"
# At start the control program opens these for every application in applications.xml and gives up at
# the first one that is missing, so the package needs them even when they are empty.
APP_CATEGORIES = ("objects", "alarmobjects", "shadowobjects/realobjects")
BASIC_CATEGORIES = ("alarmobjects", "configurationobjects/first", "fileobjects", "processobjects",
                    "programobjects", "shadowobjects/realobjects")
FACTORY = "90d7cbb88b077a91f6844cc49dbf887e554c6671fa398f04e093e71695e5aef1"

DIR_ATTR = (stat.S_IFDIR | 0o755) << 16 | 0x10
FILE_ATTR = (stat.S_IFREG | 0o644) << 16
ERRORS = (OSError, ValueError)

REFUSED = "The controller refused the package. Its application was not changed."
NO_START = "No new start of the control program was seen. Check the controller."
FAILED = "The control program did not start with the new application. Send the backup back."
NO_IO = ("The control program started, but it cannot set up the I/O board, so inputs and outputs do not "
         "work. Send the backup back.")
OLD = "The control program started with the old application. The package was not taken into use."


def sha(data):
    return hashlib.sha256(data).hexdigest()


class NoAnswer(OSError):
    """The request was sent in full, but its answer never came."""


class LoaderClient:
    """The controller's file server: procedures 4 (upload), 5 (download) and 9 (list).

    Kept apart from outool's property client, which refuses file calls. The only file it can write
    is the application package.
    """

    def __init__(self, host, source=None, timeout=12):
        self.host = str(ipaddress.IPv4Address(host))
        self.source = (str(ipaddress.IPv4Address(source)), 0) if source else None
        self.timeout = timeout
        self.port = None  # the file server's, from the portmapper

    def _exchange(self, port, program, version, proc, body, timeout):
        xid = secrets.randbits(32)
        tx = words(xid, 0, 2, program, version, proc, 0, 0, 0, 0) + body
        deadline = time.monotonic() + timeout
        with socket.create_connection((self.host, port), timeout, self.source) as s:
            s.sendall(words(0x80000000 | len(tx)) + tx)
            try:
                data = record(s, deadline)
            except OSError as error:  # timeouts and closed connections
                raise NoAnswer(f"no answer: {error}") from None
        return reply(data, xid)

    def _call(self, proc, body, timeout=None):
        if self.port is None:
            query = words(DEVICE, 1, socket.IPPROTO_TCP, 0)
            port = XDR(self._exchange(111, PMAP, 2, 3, query, self.timeout)).uint()
            if not 0 < port <= 65535:
                raise ValueError("the controller's file server is not running")
            self.port = port
        return self._exchange(self.port, DEVICE, 1, proc, body, timeout or self.timeout)

    def send_package(self, data, timeout=120):
        """Returns the controller's status (0 = stored), or None if it did not answer."""
        # string path; union { int kind; string name }; string; string; string code; opaque data
        body = (opaque(PACKAGE.encode()) + words(1) + opaque(b"File") * 3
                + opaque(SERVICE_CODE) + opaque(data))
        try:
            return XDR(self._call(4, body, timeout)).uint()
        except NoAnswer:
            return None

    def download_file(self, path, timeout=None):
        r = XDR(self._call(5, opaque(path.encode()), timeout))
        name = r.blob()
        if r.uint():
            r.blob()
        for _ in range(3):
            r.blob()
        content = r.blob()
        if name != path.encode():
            raise ValueError(f"the controller did not return {path}")
        return content

    def list_dir(self, path, timeout=None):
        """Entries of a folder. The controller lists a missing folder as an empty one."""
        r = XDR(self._call(9, opaque(path.encode()), timeout))
        entries, more = [], 1
        while more:
            kind, name, _, more = r.uint(), r.blob().decode("latin1"), r.uint(), r.uint()
            if more not in (0, 1):
                raise ValueError("invalid list marker")
            entries.append(dict(kind=kind, name=name))
        if entries[0]["name"] != path:
            raise ValueError("directory header mismatch")
        return [e for e in entries[1:] if e["name"] not in (".", "..")]


def application_names(xml):
    try:
        found = ET.fromstring(xml).findall("application")
    except ET.ParseError as error:
        raise ValueError(f"applications.xml cannot be read: {error}") from None
    return [a.get("name") for a in found if a.get("name")]


def identify(client):
    """The controller's current application and versions. Reads only."""
    xml = client.download_file(APPLICATIONS)
    names = application_names(xml)
    out = dict(host=client.host, application_sha256=sha(xml),
               application="BindingApplication (factory)" if sha(xml) == FACTORY else "Other application",
               applications=names, application_count=len(names))
    for label, path in (("device", "/root/ftproot/deviceversion.txt"),
                        ("firmware", "/root/fwversion/firmwareversion.txt")):
        try:
            out[label] = client.download_file(path).decode("latin1").strip()
        except ERRORS:
            pass
    return out


def read_ethernet(client):
    """The controller's own EthernetPort object, which keeps its address."""
    return client.download_file(DEVICE_ROOT + "/" + ETHERNET)


def _walk(client, path, rel, files):
    for entry in client.list_dir(path):
        child = "/" + entry["name"]
        if entry["kind"] == 1:
            _walk(client, path + child, rel + child, files)
        else:
            files[rel + child] = client.download_file(path + child)


def backup_device(client):
    """The controller's application folders as {relative path: bytes}.

    A read error stops the copy, so a partial one never passes for a backup.
    """
    files = {}
    for folder in APP_FOLDERS:
        _walk(client, DEVICE_ROOT + "/" + folder, folder, files)
    _check_contents(files, "the controller's copy")
    return files


def _check_contents(files, where):
    if "configurations/applications.xml" not in files:
        raise ValueError(f"configurations/applications.xml is missing from {where}")
    if not any(f.startswith("objects/") for f in files):
        raise ValueError(f"objects/ is empty in {where}")
    if not any(f.startswith("primitivetypes/") and f.endswith(".so") for f in files):
        raise ValueError(f"primitivetypes/ has no .so files in {where}")


def _check_io_points(files):
    """The I/O board cannot be set up if its list names a point that the application does not have."""
    names = {path.rsplit("/", 1)[-1] for path in files}
    for path, data in files.items():
        if path.startswith("configurations/ioextensionbus/"):
            points = [p.decode() for p in re.findall(rb"^(\d+);", data, re.MULTILINE)]
            missing = [p for p in points if f"Object{p}" not in names]
            if missing:
                raise ValueError(f"{path} belongs to another application: objects/ does not have its "
                                 f"I/O points {', '.join(missing)}")


def build_package(device_dir, keep_ethernet=None):
    """Zip a compiled Device/ folder for the controller. Returns (zip bytes, report).

    keep_ethernet is the controller's own EthernetPort object. Other top-level folders and hidden
    files such as .DS_Store are left out and named in the report.
    """
    root = Path(device_dir)
    files, dirs, ignored = {}, set(APP_FOLDERS), set()
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if rel.parts[0] not in APP_FOLDERS:
            ignored.add(rel.parts[0])
        elif any(part.startswith(".") for part in rel.parts):
            ignored.add(rel.as_posix())
        elif path.is_dir():
            dirs.add(rel.as_posix())
        else:
            files[rel.as_posix()] = path.read_bytes()
    _check_contents(files, str(root))
    _check_io_points(files)
    names = application_names(files["configurations/applications.xml"])
    if keep_ethernet is not None:
        files[ETHERNET] = keep_ethernet
    dirs.add("objects/deviceobject")
    dirs.update(f"objects/{name}/{category}" for name in names for category in APP_CATEGORIES)
    dirs.update(f"objects/basicobjects/{category}" for category in BASIC_CATEGORIES)
    for path in [*files, *dirs]:
        parts = path.split("/")
        dirs.update("/".join(parts[:i]) for i in range(1, len(parts)))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(dirs):
            info = zipfile.ZipInfo(f"Device/{path}/")
            info.external_attr = DIR_ATTR
            z.writestr(info, b"")
        for path in sorted(files):
            info = zipfile.ZipInfo(f"Device/{path}")
            info.external_attr, info.compress_type = FILE_ATTR, zipfile.ZIP_DEFLATED
            z.writestr(info, files[path])
    data = buffer.getvalue()
    return data, dict(
        files=len(files), dirs=len(dirs), bytes=len(data), sha256=sha(data), applications=names,
        applications_sha256=sha(files["configurations/applications.xml"]),
        primitives=sum(f.startswith("primitivetypes/") and f.endswith(".so") for f in files),
        keeps_address=keep_ethernet is not None, ignored=sorted(ignored))


def _lines(log):
    return log.replace(b"\0", b"").decode("latin1").splitlines()


def wait_for_start(client, old_log, poll=10, deadline=300):
    """Wait until the control program has been started again. Returns its log, or None.

    A successful start is looked at once more on the next round, because trouble with the I/O board
    shows up at that time. A start that is cut short does not count. The controller restarts itself
    if it finds an unfinished file.
    """
    begin, seen = time.monotonic(), None
    while time.monotonic() - begin < deadline:
        time.sleep(poll)
        try:
            log = client.download_file(START_LOG)
        except ERRORS:
            client.port = None  # after a restart the file server can have another one
            continue
        start = _lines(log)[:1]  # the first line has the time of the start
        if start == _lines(old_log)[:1]:
            continue
        if START_FAILED in log or STARTED in log and start == seen:
            return log
        if STARTED in log:
            seen = start
    return None


def deploy(client, device_dir, backup_dir, say=lambda text: None):
    """Back up, send and wait for the control program to start.

    report["ok"] is true only if the program's own log says that it started and does not complain
    about the I/O board, and its application list is the one that was sent. Errors before anything
    is sent are raised.
    """
    build_package(device_dir)  # an unusable folder stops here
    report = dict(ok=False, before=identify(client))
    ethernet, old_log = read_ethernet(client), client.download_file(START_LOG)
    files = backup_device(client)
    if sha(files["configurations/applications.xml"]) != report["before"]["application_sha256"]:
        raise ValueError("the application changed while it was being copied")
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(mode=0o700, parents=True)  # it can hold passwords and phone numbers
    for rel, data in files.items():
        target = backup_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    report["backup"] = dict(dir=str(backup_dir), files=len(files))
    say(f"Backup: {backup_dir} ({len(files)} files)")

    package, report["package"] = build_package(device_dir, keep_ethernet=ethernet)
    try:
        say("Sending the application and waiting for it to start. This takes a few minutes.")
        if client.send_package(package):
            report["message"] = REFUSED
            return report
        log = wait_for_start(client, old_log)
        report["update_log"] = _lines(client.download_file(UPDATE_LOG))
        report["application_sha256"] = sha(client.download_file(APPLICATIONS))
    except ERRORS as error:
        report["message"] = f"Contact was lost after sending began ({error}). Check the controller."
        return report
    if log is None:
        report["message"] = NO_START
    elif STARTED not in log:
        report["message"] = FAILED
    elif report["application_sha256"] != report["package"]["applications_sha256"]:
        report["message"] = OLD
    elif IO_FAILED in log.split(STARTED, 1)[1]:
        report["message"] = NO_IO
    else:
        report["ok"] = True
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ouflex_loader",
        description="Send a ready-made application to a legacy Ouflex. For test controllers only.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("identify", help="show the controller's application (reads only)")
    command.add_argument("host")
    command = commands.add_parser("preview", help="show what would be sent (no connection)")
    command.add_argument("folder", help="compiled Device/ folder")
    command = commands.add_parser("deploy", help="back up, send and wait for the start")
    command.add_argument("host")
    command.add_argument("folder", help="compiled Device/ folder")
    command.add_argument("--yes", action="store_true",
                         help="confirm that the controller's application is replaced")
    args = parser.parse_args(argv)
    try:
        if args.command == "preview":
            report = build_package(args.folder)[1]
        elif args.command == "identify":
            report = identify(LoaderClient(args.host))
        elif not args.yes:
            print("Nothing was sent. deploy replaces the controller's application. "
                  "Add --yes to confirm.", file=sys.stderr)
            return 2
        else:
            client, folder = LoaderClient(args.host), Path(args.folder).resolve()
            backup = folder.parent / f"backup-{client.host}-{datetime.now():%Y%m%d-%H%M%S}"
            report = deploy(client, folder, backup, lambda text: print(text, file=sys.stderr, flush=True))
    except ERRORS as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
