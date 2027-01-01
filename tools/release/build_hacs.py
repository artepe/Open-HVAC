"""Write the files of the repository that HACS installs Open HVAC from.

usage: python tools/release/build_hacs.py FOLDER [--version 1.1.0]

HACS supports one integration per repository and needs all of its files in the repository. Here
there are three integrations, and the drivers of open_hvac are added when it is packaged. The
other repository therefore holds the finished integration. See docs/releases/hacs.md.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.release.build_releases import files_for, ha_drivers, source_bytes, tracked  # noqa: E402

INTEGRATION = "custom_components/open_hvac"
TEMPLATE = "tools/release/hacs/"
MARKETPLACE = "https://github.com/artepe/open-hvac-marketplace"


def contents(files):
    """(path in this repository, path in the HACS repository) for every file."""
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
    manifest = json.loads(source_bytes(f"{INTEGRATION}/manifest.json"))
    if version not in (None, manifest["version"]):
        raise SystemExit(f"The integration has version {manifest['version']}, not {version}")
    # Home Assistant should direct Marketplace users to the repository they installed.
    manifest["documentation"] = MARKETPLACE
    manifest["issue_tracker"] = f"{MARKETPLACE}/issues"
    # Validate all inputs and destinations before removing a previous integration.
    payload = {}
    for source, target in contents(tracked()):
        path = folder / target
        if not path.is_relative_to(folder) or path.resolve() != path or path in payload:
            raise ValueError(f"Invalid or duplicate HACS destination: {target}")
        if target == f"{INTEGRATION}/manifest.json":
            payload[path] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        else:
            payload[path] = source_bytes(source)
    if (folder / INTEGRATION).exists():
        shutil.rmtree(folder / INTEGRATION)
    for path, data in payload.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return manifest["version"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--version", help="stop unless the integration has this version")
    args = parser.parse_args()
    print("Open HVAC", build(args.folder, args.version), "written to", args.folder)
