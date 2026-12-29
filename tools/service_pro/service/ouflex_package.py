"""The package of a compiled application: a zip of its Device folder in the form that the controller unpacks.

Nothing here opens a network connection. ouflex_loader sends a package to a test controller.
"""

import io
import re
import stat
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import ouflex_model as model
from ouflex_model import digest as sha, require

# EthernetPort: address, gateway and DHCP. The controller's own object replaces the package's.
ETHERNET = "objects/basicobjects/configurationobjects/Object562888704"
DEVICE_OBJECT = "objects/deviceobject/deviceobject"
DIR_ATTR = (stat.S_IFDIR | 0o755) << 16 | 0x10
FILE_ATTR = (stat.S_IFREG | 0o644) << 16


def application_names(xml):
    try:
        found = ET.fromstring(xml).findall("application")
    except ET.ParseError as error:
        raise ValueError(f"applications.xml cannot be read: {error}") from None
    return [a.get("name") for a in found if a.get("name")]


def starts(files):
    """How many starts of the control program the device object has counted, or None."""
    try:
        return model.TextObject.parse(files[DEVICE_OBJECT]).starts
    except (KeyError, ValueError):
        return None


def check_contents(files, where):
    if "configurations/applications.xml" not in files:
        raise ValueError(f"configurations/applications.xml is missing from {where}")
    if not any(f.startswith("objects/") for f in files):
        raise ValueError(f"objects/ is empty in {where}")
    if not any(f.startswith("primitivetypes/") and f.endswith(".so") for f in files):
        raise ValueError(f"primitivetypes/ has no .so files in {where}")


def check_io_points(files):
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
    check_contents(files, str(root))
    check_io_points(files)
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
