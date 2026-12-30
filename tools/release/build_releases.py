"""Build one release archive per controller from the files tracked in git.

usage: python tools/release/build_releases.py [--out dist] [component ...]

Each archive includes the component, its README and LICENSE.
The release notes for GitHub are in docs/releases/<component>.md.
"""
import argparse
import fnmatch
import hashlib
import json
import posixpath
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GITHUB = "https://github.com/artepe/Open-HVAC/blob/main/"
RELATIVE_LINK = re.compile(r"(?<=\]\()(?![a-z]+:|#)([^)#\s]+)")

RELEASE_TERMS = (
    "\n\n## License\n\n"
    "Open-HVAC is available under the [MIT License](LICENSE).\n"
)

# component: (version, readme inside the archive, tracked paths to include)
COMPONENTS = {
    "home-assistant": ("1.3.0", "docs/HOME_ASSISTANT.md", [
        "custom_components/open_hvac/*", "docs/MOVE_TO_OPEN_HVAC.md", "tools/service_pro/nibe/ha_relay.py",
        "tools/service_pro/nibe/f1345_points.py", "tools/service_pro/nibe/nibe_emmy.py",
        "tools/service_pro/nibe/emmy_session.py", "modules/nibe-f1355/LOG.SET"]),
    "service-desk": ("1.1.1", "docs/SERVICE_DESK.md", [
        "tools/service_desk/*.py", "tools/service_desk/index.html", "tools/service_desk/demo.js",
        "tools/release/desk.py", "custom_components/open_hvac/desk/desk.js",
        "tools/fidelix/__init__.py", "tools/thermia/__init__.py", "tools/thermia/points.py",
        "tools/thermia/registers.json", "tools/daikin/__init__.py", "tools/daikin/profile.py",
        "tools/daikin/recording.py"]),
    "eh800b": ("1.0.1", "docs/EH800B_USB.md", [
        "custom_components/ouman_eh800/*", "docs/EH800B_USB.md", "docs/EH800B_USB_PROTOCOL.md",
        "docs/ouman/eh800b/README.md", "tools/eh800/README.md",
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
    "eh203-panel": ("0.3.0", "tools/eh203_panel/README.md", [
        "ouman_native/__init__.py", "ouman_native/profile.py", "ouman_native/protocol.py",
        "ouman_native/serial_client.py", "ouman_native/eh203.py", "ouman_native/eh203_alarms.py",
        "docs/ouman/eh203/fields.csv", "docs/ouman/eh203/NOTICE.txt",
        "tools/eh203_capture.py", "tools/eh203_analyze.py",
        "tools/eh203_panel/*.py", "tools/eh203_panel/simulated.json",
        "tools/eh203_panel/index.html", "tools/eh203_panel/icon.svg",
        "tools/eh203_panel/panel.css", "tools/eh203_panel/panel.js",
        "tools/eh203_panel/emergency.html", "tools/eh203_panel/emergency.css",
        "tools/eh203_panel/emergency.js", "tools/eh203_panel/lcd.js",
        "tools/eh203_panel/wifi.html", "tools/eh203_panel/qr.swift"]),
    "nibe-f1355": ("0.1.0-alpha.2", "modules/nibe-f1355/README.md", [
        "modules/nibe-f1355/*.py", "modules/nibe-f1355/*.json", "modules/nibe-f1355/LOG.SET"]),
}
# Advanced includes the installable Home Assistant component and a separate local workbench.
# Enumerate the compiler modules explicitly. No live application loader or vendor inputs.
COMPONENTS["advanced"] = ("1.3.0", "docs/ADVANCED.md", [
    *COMPONENTS["home-assistant"][2], *COMPONENTS["service-desk"][2], *COMPONENTS["eh203-panel"][2],
    "advanced.py", "docs/ADVANCED_FI.md", "docs/HOME_ASSISTANT.md", "docs/SERVICE_DESK.md",
    "docs/ouman/ouflex/ouflex-a.md", "docs/ouman/ouflex/compiler/*.json",
    "docs/ouman/ouflex/compiler/APPLICATION.md", "docs/ouman/ouflex/compiler/CLOCK.md",
    "docs/ouman/eh800b/README.md", "docs/PID_KNOWN_ISSUES.md",
    "tools/eh800/*.py", "tools/eh800/editor.html", "tools/eh800/display.html",
    "tools/eh800/pi.html", "tools/eh800/README.md",
    "tools/advanced/console.py", "tools/advanced/workbench.py", "tools/advanced/studio.html",
    "tools/advanced/points.py", "tools/advanced/mango.py", "docs/EH800B_USB.md",
    "docs/EH800B_USB_PROTOCOL.md", "tools/service_pro/service/eh800_tool.py",
    "tools/service_pro/service/drivers/ouman/eh800.py", "tools/service_pro/service/ouman_image.py",
    "tools/service_pro/service/ouman_usb.py",
    "tools/service_pro/service/ouflex_app.py", "tools/service_pro/service/ouflex_arm.py",
    "tools/service_pro/service/ouflex_base.py", "tools/service_pro/service/ouflex_blocks.py",
    "tools/service_pro/service/ouflex_blocks.json",
    "tools/service_pro/service/ouflex_compiler.py", "tools/service_pro/service/ouflex_model.py",
    "tools/service_pro/service/ouflex_plant.py", "tools/service_pro/service/ouflex_runtime.py",
    "tools/service_pro/service/ouflex_verify.py", "tools/eh203_panel/README.md",
    "tools/service_pro/c203/c203_*.py", "tools/service_pro/c203/check_*.py",
    "tools/service_pro/c203/README.md", "tools/service_pro/c203/USB.md",
    "tools/service_pro/s203/s203_usb.py", "tools/service_pro/s203/s203.json", "tools/service_pro/s203/USB.md",
    "tools/service_pro/nibe/nibe_map.py", "tools/service_pro/nibe/README.md",
    "tools/airfi/*.py", "tools/airfi/README.md", "tools/thermia/*.py", "tools/thermia/README.md",
    "tools/thermia/report.png", "tools/daikin/*.py", "tools/daikin/README.md", "tools/fidelix/*.py",
    "tools/fidelix/README.md", "tools/nibe_wifi/*.py", "tools/nibe_wifi/static/*", "tools/nibe_wifi/README.md",
    "modules/nibe-f1355/nibe_live.py", "modules/nibe-f1355/nibe_write.py", "modules/nibe-f1355/nibegw.py",
    "modules/nibe-f1355/registers.json", "modules/nibe-f1355/writable.json", "modules/nibe-f1355/README.md",
])
EXCLUDE = ["*/.gitignore", "*/__pycache__/*"]

# Ship the same drivers as the command line tools. Never bundle local maps,
# captures, settings, firmware or additional files from the build machine.
HA_DRIVERS = (
    "tools/airfi/airfi.py",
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
    if not (ROOT / ".git").exists():
        raise SystemExit("Build from a Git checkout to exclude untracked local files")
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout.rstrip("\0").split("\0") if out.stdout else []


def source_revision():
    """Do not attribute an exported source tree to a parent repository."""
    if not (ROOT / ".git").exists():
        return None, None
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT,
                                         stderr=subprocess.DEVNULL, text=True).strip()
        changes = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                          cwd=ROOT, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return commit, bool(changes)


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


def source_bytes(path):
    """Package only regular files in this checkout, never a link to a local capture."""
    file = ROOT / path
    if not file.is_relative_to(ROOT) or file.resolve() != file or not file.is_file():
        raise ValueError(f"Expected a regular file in this checkout: {path}")
    return file.read_bytes()


def build(name, out, files):
    """Replace a previous archive only after a complete, readable build."""
    with TemporaryDirectory(dir=out) as staging:
        archive = _build(name, Path(staging), files)
        with zipfile.ZipFile(archive) as package:
            if package.testzip() is not None:
                raise ValueError("Archive verification failed")
        return archive.replace(out / archive.name)


def _build(name, out, files):
    version, readme, patterns = COMPONENTS[name]
    stem = "open-hvac-%s-%s" % (name, version)
    target = out / (stem + ".zip")
    chosen = files_for(patterns, files)
    if name == "advanced":
        missing = [pattern for pattern in patterns if not any(fnmatch.fnmatch(path, pattern) for path in chosen)]
        if missing:
            raise ValueError(f"Missing tracked Advanced inputs: {missing}")
    packed = [*chosen, "LICENSE"]
    commit, dirty = source_revision()
    hashes = {}
    entries = set()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        def add(path, data, day=15):
            if path in entries:
                raise ValueError(f"Duplicate package path: {path}")
            entries.add(path)
            info = zipfile.ZipInfo(f"{stem}/{path}", date_time=(2026, 12, day, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, data, zipfile.ZIP_DEFLATED)
            if path != "BUILD.json":
                hashes[path] = hashlib.sha256(data).hexdigest()

        for f in chosen:
            data = source_bytes(f)
            if name == "advanced" and f == "custom_components/open_hvac/drivers/__init__.py":
                data = b'"""Open HVAC Advanced bundled drivers."""\nADVANCED = True\n'
            if f == "custom_components/open_hvac/manifest.json":
                # The manual ZIP also supports Core 2026.3–10, before pyserial was built in.
                integration = json.loads(data)
                if name == "advanced":
                    integration["name"] = "Open HVAC Advanced"
                    integration["version"] = version + "+advanced.1"
                    integration["documentation"] = GITHUB + "docs/ADVANCED.md"
                integration.setdefault("requirements", []).append("pyserial>=3.5")
                data = (json.dumps(integration, indent=2) + "\n").encode()
            add(f, relink(data, f, f, packed) if f.endswith(".md") else data)
        if "tools/release/check_package.py" not in files:
            raise ValueError("Missing tracked package checker")
        extra = [("LICENSE", "LICENSE"), (readme, "README.md"),
                 ("tools/release/check_package.py", "check_package.py")]
        if name in ("home-assistant", "service-desk", "advanced"):
            if __package__:
                from .desk import page
            else:
                from desk import page

            def asset(path):
                if path not in files:
                    raise ValueError(f"Missing tracked Service Desk asset: {path}")
                return source_bytes(path)

            add("Service-Desk.html", page(asset))
        if name == "advanced":
            extra.extend([
                ("tools/advanced/serial_controls.py", "custom_components/open_hvac/drivers/serial_controls.py"),
                *((f"custom_components/ouman_ouflex/{module}.py", f"tools/advanced/fieldbus/{module}.py")
                  for module in ("modbus", "session", "pointmap")),
            ])
        if name in ("home-assistant", "advanced"):
            if __package__:
                from .guides import documents
            else:
                from guides import documents
            extra.extend(ha_drivers(files))
            for filename, pdf in documents():
                add(f"guides/{filename}", pdf, day=16)
        for src, dst in extra:
            if src not in files:
                raise ValueError(f"Missing tracked package file: {src}")
            data = source_bytes(src)
            if dst == "README.md":
                check = ("\n\n## Check the extracted package\n\n"
                         "Run `python3 -I -S check_package.py` from the extracted folder with Python 3.10 "
                         "or later to check the packaged files against `BUILD.json`. "
                         "This local check does not authenticate the publisher.\n")
                data = relink(data, src, dst, packed).rstrip() + (check + RELEASE_TERMS).encode("utf-8")
            add(dst, data)
        manifest = {"component": name, "version": version, "commit": commit,
                    "tracked_dirty": dirty, "sha256": hashes}
        add("BUILD.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))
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
