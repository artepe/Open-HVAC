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

import ouflex_model as model
from ouflex_model import digest as sha, require
from outool.rpc import PMAP, XDR, opaque, record, reply, words

DEVICE = 0x20000004  # the file server's RPC program
SERVICE_CODE = b"1324"  # fixed code the file server expects, as in ouflex_display.py
DEVICE_ROOT = "/root/Device"
APPLICATIONS = DEVICE_ROOT + "/configurations/applications.xml"
PACKAGE = "/root/ftproot/new_application/app.zip"  # the only file written to the controller
UPDATE_LOG = "/root/ftproot/lastupdate.txt"  # the update thread's account of the last exchange
START_LOG = "/root/errordebug.txt"  # begins anew at every start of the control program
START_PROPERTIES = {116, 154}  # the only properties of the device object that a start changes
STARTED, START_FAILED = b"MASTER INIT SUCCEEDED", b"System initialization failed"
IO_FAILED = b"IO board configure failed"  # repeated for as long as the I/O board cannot be set up

# The folders the controller exchanges and backs up. Anything else in the zip would be unpacked over
# the platform's own files, so nothing else is packed.
APP_FOLDERS = model.FOLDERS
# EthernetPort: address, gateway and DHCP. The controller's own object replaces the package's.
ETHERNET = "objects/basicobjects/configurationobjects/Object562888704"
DEVICE_OBJECT = "objects/deviceobject/deviceobject"
UNFINISHED = ".ofh"  # the controller writes an object to such a file first and then renames it
PROFILE = dict(device="2.3.3", firmware="1.0.10", platform="1.8.6")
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


class NoAnswer(OSError):
    """The request was sent in full, but its answer never came."""


class BeingWritten(ValueError):
    """The controller was saving an object while its folder was read."""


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
                        ("firmware", "/root/fwversion/firmwareversion.txt"),
                        ("platform", DEVICE_ROOT + "/version/swversion.txt")):
        try:
            out[label] = client.download_file(path).decode("latin1").strip()
        except ERRORS:
            pass
    return out


def read_ethernet(client):
    """The controller's own EthernetPort object, which keeps its address."""
    return client.download_file(DEVICE_ROOT + "/" + ETHERNET)


def _walk(client, path, rel, files):
    require(rel.count("/") <= 12, "unexpected directory depth")
    seen = set()
    for entry in client.list_dir(path):
        child = "/" + model.safe_name(entry["name"])
        if child.endswith(UNFINISHED):
            raise BeingWritten(f"the controller is still writing {rel + child}")
        require(child not in seen and entry["kind"] in (1, 2), f"unexpected directory entry {child}")
        seen.add(child)
        if entry["kind"] == 1:
            _walk(client, path + child, rel + child, files)
        else:
            files[rel + child] = client.download_file(path + child)


def backup_device(client):
    """The controller's application folders as {relative path: bytes}.

    A read error stops the copy, so a partial one never passes for a backup. If the controller is
    just saving an object, the copy begins again.
    """
    for attempt in range(5):
        files = {}
        try:
            for folder in APP_FOLDERS:
                _walk(client, DEVICE_ROOT + "/" + folder, folder, files)
        except BeingWritten:
            if attempt == 4:
                raise
            time.sleep(10)
        else:
            _check_contents(files, "the controller's copy")
            return files


def starts(files):
    """How many starts of the control program the device object has counted, or None."""
    try:
        return model.TextObject.parse(files[DEVICE_OBJECT]).starts
    except (KeyError, ValueError):
        return None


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
    files, dirs, ignored = model.read_files(root)
    _check_contents(files, str(root))
    _check_io_points(files)
    if DEVICE_OBJECT in files:
        require(model.TextObject.parse(files[DEVICE_OBJECT]).name != model.DRAFT,
                f"{root} is a draft without the settings of a controller. Build it from a backup of yours")
    names = application_names(files["configurations/applications.xml"])
    if keep_ethernet is not None:
        files[ETHERNET] = keep_ethernet
    dirs.update(model.application_dirs(names))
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
    hashes = model.manifest(files)
    require(model.manifest(unpack_package(data)) == hashes, "package readback mismatch")
    return data, dict(
        hashes=hashes, files=len(files), dirs=len(dirs), bytes=len(data), sha256=sha(data), applications=names,
        applications_sha256=sha(files["configurations/applications.xml"]),
        primitives=sum(f.startswith("primitivetypes/") and f.endswith(".so") for f in files),
        keeps_address=keep_ethernet is not None, ignored=sorted(ignored))


def unpack_package(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(archive.testzip() is None, "invalid package CRC")
        return {p.filename[len("Device/"):]: archive.read(p) for p in archive.infolist() if not p.is_dir()}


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


def check_version(info):
    require(all(info.get(k) == v for k, v in PROFILE.items()),
            "missing or unsupported version, expected device 2.3.3, firmware 1.0.10, platform 1.8.6")


def verify_backup(path, hashes):
    files, _, ignored = model.read_files(path)
    require(not ignored and model.manifest(files) == hashes, "backup files have changed")
    model.Device(files).audit()
    package, report = build_package(path)
    require(report["hashes"] == hashes and unpack_package(package) == files, "restore rehearsal failed")
    return report["sha256"]


def plan_path(backup):
    return backup.with_name(backup.name + ".plan.json")


def confirmation(report):
    """Bind the human review to the target, previous application, maps and exact outgoing zip."""
    return dict(before=report["before"], maps=report["modbus"], package=report["package"]["sha256"],
                board=report["backup"]["hashes"][model.BOARD])


def prepare(client, device_dir, backup_dir, say=lambda text: None):
    """No controller writes. Rehearse restoring the backup before preparing a transfer."""
    package, meta = build_package(device_dir)
    target = model.Device(unpack_package(package))
    target.audit()
    recovery = plan_path(Path(device_dir))
    if recovery.is_file():
        saved = json.loads(recovery.read_text())
        require(verify_backup(device_dir, saved["backup"]["hashes"]) == saved["rollback"]["sha256"],
                "the selected restore folder no longer matches the original plan")
    sidecar = Path(device_dir).parent / "build.json"
    if sidecar.exists() and Path(device_dir).name == "Device":
        build = json.loads(sidecar.read_text())
        require(build["generated"]["hashes"] == meta["hashes"], "compiled files changed since build")
    before = identify(client)
    check_version(before)
    old_log = client.download_file(START_LOG)
    require(STARTED in old_log and START_FAILED not in old_log and IO_FAILED not in old_log.split(STARTED)[-1],
            "controller has no clean start")
    files = backup_device(client)
    original = model.Device(files)
    original.audit()
    require(sha(files[model.XML]) == before["application_sha256"], "application changed during backup")
    require(ETHERNET in files and read_ethernet(client) == files[ETHERNET], "Ethernet object changed")
    backup = Path(backup_dir)
    backup.mkdir(mode=0o700, parents=True)
    for rel, data in files.items():
        dest = backup / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    hashes = model.manifest(files)
    restore = verify_backup(backup, hashes)
    say(f"Verified backup: {backup} ({len(files)} files)")
    package, final = build_package(device_dir, keep_ethernet=files[ETHERNET])
    require(final["hashes"] == {**meta["hashes"], ETHERNET: hashes[ETHERNET]},
            "source files changed during backup")
    effective = model.Device(unpack_package(package))
    effective.audit()
    faulty = effective.empty_texts() - original.empty_texts()
    if recovery.is_file() and faulty:  # a verified backup must always go back
        say(f"The backup has {len(faulty)} values with an empty display text. Do not write to them.")
    else:
        require(not faulty, f"values {sorted(faulty)} have an empty display text, which can stop the control "
                            "program at the next write. Compile the application again")
    report = dict(before=before, package=final, modbus=model.compare_maps(original, effective),
                  backup=dict(dir=str(backup.resolve()), files=len(files), hashes=hashes, starts=starts(files)),
                  rollback=dict(sha256=restore, automatic=False,
                                action="Keep power on. Check startup and outputs. Review the saved folder "
                                       "with preflight and confirm a separate restore only on the isolated bench."))
    path = plan_path(backup)
    report["plan"] = str(path.resolve())
    with path.open("x") as stream:
        json.dump(report, stream, indent=2)
    saved = json.loads(path.read_text())
    require(saved == json.loads(json.dumps(report)), "failed to verify the recovery plan")
    return saved, package, old_log


def deploy(client, device_dir, backup_dir, say=lambda text: None, *, approved):
    """Run a fresh read-only preflight. Only send the package reviewed by the operator."""
    report, package, old_log = prepare(client, device_dir, backup_dir, say)
    require(confirmation(approved) == confirmation(report), "the reviewed deployment has changed")
    require(identify(client) == report["before"] and _lines(client.download_file(START_LOG))[:1]
            == _lines(old_log)[:1], "the target changed after backup")
    require(verify_backup(backup_dir, report["backup"]["hashes"]) == report["rollback"]["sha256"],
            "the recovery package changed")
    report["ok"] = False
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
        try:
            live = backup_device(client)
            model.Device(live).audit()
            actual = model.manifest(live)
            expected = report["package"]["hashes"]
            changed = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
            report["readback"] = dict(hashes=actual, changed=changed)
            count = None
            if DEVICE_OBJECT in changed and DEVICE_OBJECT in expected and DEVICE_OBJECT in actual:
                sent = unpack_package(package)
                old, new = (model.TextObject.parse(tree[DEVICE_OBJECT]).properties for tree in (sent, live))
                different = {p.number for p in old if p not in new} | {p.number for p in new if p not in old}
                report["readback"]["device_properties_changed"] = sorted(different)
                if different <= START_PROPERTIES and starts(live) and starts(sent) is not None:
                    count = report["readback"]["starts"] = starts(live) - starts(sent)
            # The controller can start a second time by itself. Fewer than one start means another kind of change.
            report["ok"] = all(k.startswith("logs/") or k == DEVICE_OBJECT and count and count > 0 for k in changed)
            if not report["ok"]:
                report["message"] = "The program started but application files differ. Review readback."
        except ERRORS as error:
            report["message"] = f"The program started but readback failed ({error})."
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
    command = commands.add_parser("verify-backup", help="verify a backup against its original restore plan")
    command.add_argument("plan")
    for action in ("preflight", "deploy"):
        command = commands.add_parser(action, help="check and back up" if action == "preflight"
                                      else "confirm the reviewed plan, back up again and send once")
        command.add_argument("host")
        command.add_argument("folder", help="compiled Device/ folder")
    command.add_argument("--plan", help="plan JSON from preflight")
    command.add_argument("--yes", action="store_true", help="confirm replacing the application")
    args = parser.parse_args(argv)
    try:
        if args.command == "preview":
            report = build_package(args.folder)[1]
        elif args.command == "verify-backup":
            saved = json.loads(Path(args.plan).read_text())
            backup = saved["backup"]
            restore = verify_backup(backup["dir"], backup["hashes"])
            require(restore == saved["rollback"]["sha256"], "recovery package digest mismatch")
            report = dict(ok=True, files=len(backup["hashes"]), sha256=restore)
        elif args.command == "identify":
            report = identify(LoaderClient(args.host))
        elif args.command == "deploy" and (not args.yes or not args.plan):
            print("Nothing was sent. deploy replaces the controller's application. "
                  "Review preflight first and add --plan PATH --yes to confirm.", file=sys.stderr)
            return 2
        else:
            client, folder = LoaderClient(args.host), Path(args.folder).resolve()
            backup = folder.parent / f"backup-{client.host}-{datetime.now():%Y%m%d-%H%M%S}"
            def say(text):
                print(text, file=sys.stderr, flush=True)
            if args.command == "preflight":
                report = prepare(client, folder, backup, say)[0]
            else:
                plan = json.loads(Path(args.plan).read_text())
                report = deploy(client, folder, backup, say, approved=plan)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
