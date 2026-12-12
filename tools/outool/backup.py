"""Private, flat, content-checked snapshots. No controller restore path."""
import hashlib
import json
import os
from pathlib import Path
import re
import time

APP = "/root/Device/configurations/applications.xml"
OBJECTS = "/root/Device/objects"
DESCRIPTOR = "/ftp/files/ounetDescrFile_fi-FI.xml"
BASE_FILES = ["/ftp/deviceversion.txt", DESCRIPTOR, "/ftp/files/EhnetDescrFile_fi-FI.xml",
              APP, "/root/Device/languages/Lang-FI.lng"]
RECORDS = {"OBJECT_SOFTPOINT.bin": (280, 131), "OBJECT_ANALOG_VALUE.bin": (1276, 2),
           "OBJECT_BINARY_VALUE.bin": (1278, 5)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def create(path, data):
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def dump(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def snapshot(folder, items, inventory=()):
    dest = Path(folder)
    dest.mkdir(mode=0o700)
    files = {}
    for path, data in items:
        if path in files or not data:
            raise ValueError("duplicate or empty file")
        key = digest(data)
        if not (dest / key).exists():
            create(dest / key, data)
        files[path] = key
    create(dest / "manifest.json", dump({"files": files, "inventory": list(inventory)}))
    return verify(dest)


def verify(folder):
    root = Path(folder)
    manifest = json.loads((root / "manifest.json").read_bytes())
    if not manifest["files"]:
        raise ValueError("empty snapshot")
    result = {}
    for path, key in manifest["files"].items():
        if not re.fullmatch("[a-f0-9]{64}", key) or (root / key).is_symlink():
            raise ValueError("invalid blob")
        data = (root / key).read_bytes()
        if digest(data) != key:
            raise ValueError("snapshot hash mismatch")
        result[path] = data
    return result


def inventory(client):
    todo, paths = [OBJECTS], []
    for directory in todo:
        if len(todo) > 256 or len(paths) > 4096:
            raise ValueError("inventory too large")
        time.sleep(0.25)
        for e in client.listdir(directory):
            if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._ -]{0,126}", e["name"]):
                raise ValueError("unexpected path component")
            path = directory + "/" + e["name"]
            if e["kind"] == 1:
                todo.append(path)
            elif e["kind"] == 2:
                paths.append(path)
    return paths


def selected(path):
    name = path.rsplit("/", 1)[-1]
    if name in RECORDS:
        return True
    match = re.fullmatch(r"Object(\d+)", name)
    # Omit network, user and system configuration files.
    return bool(match and int(match[1]) >> 22 in {0, 1, 2, 3, 4, 5, 9, 16, 17, 29, 131, 138})


def backup(client, folder):
    paths = inventory(client)

    def download():
        for path in BASE_FILES + [p for p in paths if selected(p)]:
            time.sleep(0.25)
            yield path, client.download(path)

    files = snapshot(folder, download(), paths)
    return dict(inventoried=len(paths), backed_up=len(files), scope="application subset")
