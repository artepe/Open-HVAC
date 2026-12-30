"""Check extracted Open-HVAC files against BUILD.json without importing the integration."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat

DOMAINS = {"home-assistant": "open_hvac", "advanced": "open_hvac",
           "ouflex": "ouman_ouflex", "eh800b": "ouman_eh800"}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate manifest field")
    return obj


def path_parts(name):
    parts = name.split("/")
    if "\\" in name or ":" in name or "\0" in name or any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid manifest path")
    return parts


def regular(root, name):
    """Treat linked inputs, including intermediate directories, as unreadable."""
    path = root
    for part in path_parts(name):
        path = path / part
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise ValueError("Linked input")
    if not stat.S_ISREG(mode):
        raise ValueError("Unexpected file type")
    return path


def manifest(folder):
    raw = regular(folder, "BUILD.json").read_text(encoding="utf-8")
    doc = json.loads(raw, object_pairs_hook=unique)
    files = doc["sha256"]
    if not isinstance(files, dict) or not {"LICENSE", "README.md"} <= files.keys():
        raise ValueError("Incomplete manifest")
    for name, digest in files.items():
        path_parts(name)
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid manifest entry")
    return doc["component"], files


def verify(folder, expected):
    counts = Counter()
    for name, wanted in expected.items():
        try:
            path = regular(folder, name)
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for block in iter(lambda: source.read(65536), b""):
                    digest.update(block)
            counts["matched" if digest.hexdigest() == wanted else "changed"] += 1
        except FileNotFoundError:
            counts["missing"] += 1
        except (OSError, ValueError):
            counts["unreadable"] += 1
    return counts


def installation(folder, component, files):
    domain = DOMAINS.get(component)
    if not domain or folder.name != domain or folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected the matching integration directory")
    prefix = f"custom_components/{domain}/"
    expected = {name.removeprefix(prefix): digest for name, digest in files.items() if name.startswith(prefix)}
    if not {"manifest.json", "__init__.py"} <= expected.keys():
        raise ValueError("Incomplete integration manifest")
    counts = verify(folder, expected)

    def scan_error(_error):
        counts["unreadable"] += 1

    # Count leftover code without reading it or displaying user-defined paths.
    for parent, directories, names in os.walk(folder, onerror=scan_error):
        for name in directories.copy():
            if name == "__pycache__":
                directories.remove(name)
            elif (Path(parent) / name).is_symlink():
                counts["linked folders"] += 1
                directories.remove(name)
        for name in names:
            path = Path(parent) / name
            if (path.suffix.lower() in {".py", ".js", ".so", ".pyd", ".pyc"}
                    and path.relative_to(folder).as_posix() not in expected):
                counts["extra code"] += 1
    return counts


def display(label, counts):
    problems = [f"{number} {state}" for state, number in sorted(counts.items()) if state != "matched" and number]
    print(f"{label} · {counts['matched']} matched" + "".join(f" · {problem}" for problem in problems))
    return not problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=Path(__file__).parent,
                        help="extracted package folder, defaults to this script's folder")
    parser.add_argument("--installed", type=Path, help="also check a matching custom_components integration folder")
    args = parser.parse_args(argv)
    try:
        component, expected = manifest(args.package)
        ok = display("Package", verify(args.package, expected))
        if args.installed:
            result = installation(args.installed, component, expected)
            ok = display("Installation", result) and ok
    except (OSError, TypeError, ValueError, KeyError, RecursionError):
        print("Cannot check these files. Select an extracted Open-HVAC package and its matching integration folder.")
        return 2
    if not ok:
        print("Review the differences before use. This check made no changes.")
        return 1
    print("Files match the included manifest. Publisher identity is outside the scope of this check.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
