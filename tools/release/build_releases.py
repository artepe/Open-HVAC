"""Build one release archive per controller from the files tracked in git.

usage: python tools/release/build_releases.py [--out dist] [component ...]

Each archive holds the component's code and documentation, LICENSE and a README.
The release notes for GitHub are in docs/releases/<component>.md.
"""
import argparse
import fnmatch
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# component: (version, readme inside the archive, tracked paths to include)
COMPONENTS = {
    "eh800b": ("1.0.0", "docs/EH800B_USB.md", [
        "custom_components/ouman_eh800/*", "docs/EH800B_USB.md", "docs/EH800B_USB_PROTOCOL.md",
        "docs/PID_KNOWN_ISSUES.md", "examples/*", "configuration.example.yaml"]),
    "ouflex": ("1.0.0", "docs/releases/ouflex.md", [
        "custom_components/ouman_ouflex/*", "tools/outool/*", "docs/ouman/ouflex/*"]),
    "c203": ("1.0.0", "tools/service_pro/c203/README.md", [
        "tools/service_pro/c203/*"]),
    "s203": ("1.0.0", "tools/service_pro/s203/USB.md", [
        "tools/service_pro/s203/*"]),
    "modbus-203": ("1.0.0", "docs/releases/modbus-203.md", [
        "ouman_203.py", "custom_components/ouman_ouflex/modbus.py"]),
    "eh201v": ("1.0.0", "docs/releases/eh201v.md", [
        "ouman_native/*"]),
}
EXCLUDE = ["*/.gitignore", "*/__pycache__/*"]


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout.splitlines()


def files_for(patterns, files):
    picked = [f for f in files if any(fnmatch.fnmatch(f, p) for p in patterns)
              and not any(fnmatch.fnmatch(f, x) for x in EXCLUDE)]
    if not picked:
        raise SystemExit("no files for %r" % patterns)
    return sorted(picked)


def build(name, out, files):
    version, readme, patterns = COMPONENTS[name]
    stem = "open-hvac-%s-%s" % (name, version)
    target = out / (stem + ".zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files_for(patterns, files):
            info = zipfile.ZipInfo("%s/%s" % (stem, f), date_time=(2026, 12, 15, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, (ROOT / f).read_bytes(), zipfile.ZIP_DEFLATED)
        for src, dst in (("LICENSE", "LICENSE"), (readme, "README.md")):
            info = zipfile.ZipInfo("%s/%s" % (stem, dst), date_time=(2026, 12, 15, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, (ROOT / src).read_bytes(), zipfile.ZIP_DEFLATED)
    return target


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("components", nargs="*", help="default: all of " + ", ".join(COMPONENTS))
    a = ap.parse_args(argv)
    unknown = set(a.components) - set(COMPONENTS)
    if unknown:
        ap.error("unknown component: " + ", ".join(sorted(unknown)))
    a.out.mkdir(parents=True, exist_ok=True)
    files = tracked()
    for name in a.components or COMPONENTS:
        print(build(name, a.out, files))


if __name__ == "__main__":
    sys.exit(main())
