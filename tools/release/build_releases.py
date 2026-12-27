"""Build one release archive per controller from the files tracked in git.

usage: python tools/release/build_releases.py [--out dist] [component ...]

Each archive includes the component, its README, LICENSE and CLA.md.
The release notes for GitHub are in docs/releases/<component>.md.
"""
import argparse
import fnmatch
import posixpath
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GITHUB = "https://github.com/artepe/Open-HVAC/blob/main/"
RELATIVE_LINK = re.compile(r"(?<=\]\()(?![a-z]+:|#)([^)#\s]+)")

RELEASE_TERMS = (
    "\n\n## License and contributions\n\n"
    "The [software license](LICENSE) permits noncommercial use and free sharing "
    "under its conditions. Sales and paid access are prohibited, including for "
    "modified versions. The [contributor agreement](CLA.md) applies when "
    "submitting changes to Open-HVAC. Users do not need to sign it.\n"
)

# component: (version, readme inside the archive, tracked paths to include)
COMPONENTS = {
    "home-assistant": ("1.0.1", "docs/HOME_ASSISTANT.md", [
        "custom_components/open_hvac/*", "docs/MOVE_TO_OPEN_HVAC.md", "tools/service_pro/nibe/ha_relay.py",
        "tools/service_pro/nibe/f1345_points.py", "tools/service_pro/nibe/nibe_emmy.py",
        "tools/service_pro/nibe/emmy_session.py", "modules/nibe-f1355/LOG.SET"]),
    "eh800b": ("1.0.1", "docs/EH800B_USB.md", [
        "custom_components/ouman_eh800/*", "docs/EH800B_USB.md", "docs/EH800B_USB_PROTOCOL.md",
        "docs/PID_KNOWN_ISSUES.md", "examples/*", "configuration.example.yaml"]),
    "ouflex": ("1.0.1", "docs/releases/ouflex.md", [
        "custom_components/ouman_ouflex/*", "tools/outool/*", "docs/ouman/ouflex/*"]),
    "c203": ("1.0.1", "tools/service_pro/c203/README.md", [
        "tools/service_pro/c203/*"]),
    "s203": ("1.0.1", "tools/service_pro/s203/USB.md", [
        "tools/service_pro/s203/*"]),
    "modbus-203": ("1.0.1", "docs/releases/modbus-203.md", [
        "ouman_203.py", "custom_components/ouman_ouflex/modbus.py"]),
    "eh201v": ("1.0.1", "docs/releases/eh201v.md", [
        "ouman_native/__init__.py", "ouman_native/profile.py", "ouman_native/protocol.py",
        "ouman_native/serial_client.py", "ouman_native/health.py"]),
    "eh203-native": ("0.1.0", "docs/ouman/EH203_RS232.md", [
        "ouman_native/__init__.py", "ouman_native/profile.py", "ouman_native/protocol.py",
        "ouman_native/serial_client.py", "ouman_native/eh203.py", "ouman_native/eh203_alarms.py",
        "docs/ouman/eh203/NOTICE.txt", "docs/ouman/eh203/alarms.md"]),
    "eh203-panel": ("0.2.0", "tools/eh203_panel/README.md", [
        "ouman_native/__init__.py", "ouman_native/profile.py", "ouman_native/protocol.py",
        "ouman_native/serial_client.py", "ouman_native/eh203.py", "ouman_native/eh203_alarms.py",
        "docs/ouman/eh203/fields.csv", "docs/ouman/eh203/NOTICE.txt",
        "tools/eh203_capture.py", "tools/eh203_analyze.py",
        "tools/eh203_panel/*.py", "tools/eh203_panel/simulated.json",
        "tools/eh203_panel/index.html", "tools/eh203_panel/icon.svg",
        "tools/eh203_panel/panel.css", "tools/eh203_panel/panel.js",
        "tools/eh203_panel/lcd.js"]),
    "nibe-f1355": ("0.1.0-alpha.2", "modules/nibe-f1355/README.md", [
        "modules/nibe-f1355/*.py", "modules/nibe-f1355/*.json", "modules/nibe-f1355/LOG.SET"]),
}
EXCLUDE = ["*/.gitignore", "*/__pycache__/*"]

# Ship the same drivers as the command line tools. Never bundle local maps,
# captures, settings, firmware or additional files from the build machine.
HA_DRIVERS = (
    "ouman_203.py", "ouman_native/eh203.py", "ouman_native/eh203_alarms.py",
    "ouman_native/__init__.py", "ouman_native/profile.py",
    "ouman_native/serial_client.py", "ouman_native/protocol.py",
    "custom_components/ouman_ouflex/modbus.py",
    "custom_components/ouman_ouflex/pointmap.py",
    "custom_components/ouman_ouflex/session.py",
    "custom_components/ouman_ouflex/ounet.py",
    "custom_components/ouman_ouflex/ftp_map.py",
    "custom_components/ouman_eh800/eh800_names.py",
    "custom_components/ouman_eh800/ouman.py",
    "tools/service_pro/c203/c203_map.py", "tools/service_pro/c203/c203_rtu.py",
    "tools/service_pro/c203/c203_usb.py", "tools/service_pro/s203/s203_usb.py",
    "tools/service_pro/nibe/f1345_points.py",
    "modules/nibe-f1355/nibe_live.py", "modules/nibe-f1355/registers.json",
)


def ha_drivers(files):
    for src in HA_DRIVERS:
        if src not in files:
            raise ValueError(f"Missing tracked driver: {src}")
        name = src if src.startswith("ouman_native/") else Path(src).name
        yield src, "custom_components/open_hvac/drivers/" + name


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout.splitlines()


def files_for(patterns, files):
    picked = [f for f in files if any(fnmatch.fnmatch(f, p) for p in patterns)
              and not any(fnmatch.fnmatch(f, x) for x in EXCLUDE)]
    if not picked:
        raise SystemExit("no files for %r" % patterns)
    return sorted(picked)


def relink(data, source, target, packed):
    """Keep the relative links of a packaged Markdown file working.

    A guide that becomes the README.md of the archive has moved. Its links point to the packed
    files, and to GitHub when a file is not in the package.
    """
    def link(match):
        path = posixpath.normpath(posixpath.join(posixpath.dirname(source), match[1]))
        if any(f == path or f.startswith(path + "/") for f in packed):
            return posixpath.relpath(path, posixpath.dirname(target) or ".")
        return GITHUB + path
    return RELATIVE_LINK.sub(link, data.decode("utf-8")).encode("utf-8")


def build(name, out, files):
    version, readme, patterns = COMPONENTS[name]
    stem = "open-hvac-%s-%s" % (name, version)
    target = out / (stem + ".zip")
    chosen = files_for(patterns, files)
    packed = [*chosen, "LICENSE", "CLA.md"]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in chosen:
            info = zipfile.ZipInfo("%s/%s" % (stem, f), date_time=(2026, 12, 15, 0, 0, 0))
            info.external_attr = 0o644 << 16
            data = (ROOT / f).read_bytes()
            z.writestr(info, relink(data, f, f, packed) if f.endswith(".md") else data,
                       zipfile.ZIP_DEFLATED)
        extra = [("LICENSE", "LICENSE"), ("CLA.md", "CLA.md"), (readme, "README.md")]
        if name == "home-assistant":
            if __package__:
                from .guides import documents
            else:
                from guides import documents
            extra.extend(ha_drivers(files))
            for filename, pdf in documents():
                info = zipfile.ZipInfo(f"{stem}/guides/{filename}", date_time=(2026, 12, 16, 0, 0, 0))
                info.external_attr = 0o644 << 16
                z.writestr(info, pdf, zipfile.ZIP_DEFLATED)
        for src, dst in extra:
            info = zipfile.ZipInfo("%s/%s" % (stem, dst), date_time=(2026, 12, 15, 0, 0, 0))
            info.external_attr = 0o644 << 16
            data = (ROOT / src).read_bytes()
            if dst == "README.md":
                data = relink(data, src, dst, packed).rstrip() + RELEASE_TERMS.encode("utf-8")
            z.writestr(info, data, zipfile.ZIP_DEFLATED)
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
