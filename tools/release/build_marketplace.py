"""Write the files of the repository that the Home Assistant Marketplace installs Open HVAC from.

usage: python tools/release/build_marketplace.py FOLDER [--version 1.1.0]

The Marketplace supports one integration per repository and needs all of its files there. Here
there are three integrations, and the drivers of open_hvac are added when it is packaged. The
other repository therefore holds the finished integration. See docs/releases/marketplace.md.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.release.build_releases import files_for, ha_drivers, tracked  # noqa: E402

INTEGRATION = "custom_components/open_hvac"
TEMPLATE = "tools/release/marketplace/"


def contents(files):
    """(path in this repository, path in the other repository) for every file."""
    for source in files_for([INTEGRATION + "/*"], files):
        yield source, source
    yield from ha_drivers(files)
    for source in files_for([TEMPLATE + "*"], files):
        yield source, source.removeprefix(TEMPLATE)
    yield "LICENSE", "LICENSE"


def build(folder, version=None):
    folder = Path(folder).resolve()
    if folder == ROOT or ROOT in folder.parents:
        raise SystemExit("Choose a folder outside this repository")
    manifest = json.loads((ROOT / INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    if version not in (None, manifest["version"]):
        raise SystemExit(f"The integration has version {manifest['version']}, not {version}")
    # Files that are no longer part of the integration must not stay behind.
    shutil.rmtree(folder / INTEGRATION, ignore_errors=True)
    for source, target in contents(tracked()):
        path = folder / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / source).read_bytes())
    return manifest["version"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--version", help="stop unless the integration has this version")
    args = parser.parse_args()
    print("Open HVAC", build(args.folder, args.version), "written to", args.folder)
