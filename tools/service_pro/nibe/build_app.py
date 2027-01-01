"""Install the NIBE F1345 EMMY COM view into a new copy of a local Service Pro Studio app."""
import argparse
import json
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile

from nibe_map import convert

HERE = Path(__file__).resolve().parent
FILES = ("emmy_session.py", "nibe_emmy.py", "nibe.js")
NAME = "OpenHVAC Service Pro NIBE"


def edit(path, old, new, count=1):
    s = path.read_text(encoding="utf-8")
    if s.count(old) != count:
        raise ValueError(f"Unsupported Service Pro version at {path.name}, marker {old[:40]}")
    path.write_text(s.replace(old, new), encoding="utf-8")


def patch(root):
    """Add the NIBE view to a copy of the app's Service folder. Stops at the first missing marker."""
    page = root / "index.html"
    marker = '<button data-page="eh800"'
    edit(page, marker, '<button data-page="nibe" class="nav-primary">NIBE · USB</button>\n' + marker)
    marker = '<div data-workspace="eh800" hidden>'
    edit(page, marker, (HERE / "nibe.html").read_text(encoding="utf-8") + marker)
    edit(page, '<script src="/eh800.js"></script>', '<script src="/eh800.js"></script><script src="/nibe.js"></script>')
    # The older EMMY mode opens and closes the port for every read, which wedges the console on macOS.
    edit(page, '<option value="nibe">NIBE F1355-28 · EMMY USB</option>',
         '<option value="nibe" disabled>NIBE EMMY USB · use the NIBE · USB view</option>', count=2)
    edit(root / "scada.js", "eh800:'Ouman EH-800", "nibe:'NIBE F1345 · USB',eh800:'Ouman EH-800")
    launch = "location.hash.slice(1):'eh203'"
    if launch not in (root / "scada.js").read_text(encoding="utf-8"):
        launch = "location.hash.slice(1):'eh800'"
    edit(root / "scada.js", launch, "location.hash.slice(1):'nibe'")
    svc = root / "service.py"
    if "NIBE_USB" in svc.read_text(encoding="utf-8"):
        raise ValueError("service.py already defines NIBE_USB")
    edit(svc, "from eh800_tool import EH800", "from eh800_tool import EH800\nfrom nibe_emmy import Service as NibeService")
    edit(svc, "/'Application Support'/'OpenHVAC Service Pro'", f"/'Application Support'/'{NAME}'")
    edit(svc, "EH800TOOL=EH800(DATA)", "EH800TOOL=EH800(DATA)\nNIBE_USB=NibeService(ROOT,DATA)")
    edit(svc, "'/eh800.js'", "'/eh800.js','/nibe.js'")
    edit(svc, "            elif self.path.startswith('/api/eh800/'):",
         "            elif self.path.startswith('/api/nibe/'):r=NIBE_USB.handle(self.path[len('/api/nibe/'):],d)\n"
         "            elif self.path.startswith('/api/eh800/'):")
    edit(svc, "            server.server_close()", "            server.server_close()\n            NIBE_USB.close()")
    # The wording of this check differs between Studio versions.
    text, found = re.subn(r"^        if sys\.platform!='darwin': raise RuntimeError\('[^'\n]*EMMY USB[^'\n]*'\)$",
                          "        raise RuntimeError('Use the NIBE · USB view. "
                          "This connection closes the port, which wedges the EMMY console.')",
                          svc.read_text(encoding="utf-8"), flags=re.M)
    if found != 1:
        raise ValueError("Unsupported Service Pro version at service.py, EMMY USB connection")
    svc.write_text(text, encoding="utf-8")


def service_first(text):
    """Declare the service window first, because SwiftUI launches the first declared window.

    The engineering workspace stays available from its toolbar."""
    studio = text.index('        Window("OpenHVAC Service Pro · Ouflex Engineering Studio"')
    service = text.index('        Window("OpenHVAC Service Pro", id: "service")', studio)
    end = text.index("\n    }", service)
    secondary = text[studio:service].rstrip() + "\n        .defaultLaunchBehavior(.suppressed)"
    primary = text[service:end].replace(".defaultLaunchBehavior(.suppressed)", ".defaultLaunchBehavior(.presented)")
    primary = primary.replace('Window("OpenHVAC Service Pro",', 'Window("OpenHVAC Service Pro · NIBE",')
    return text[:studio] + primary + "\n" + secondary + text[end:]


def install(source, output, wheel, swift=None):
    if output.suffix != ".app" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new, unused output ending in .app")
    if not (source / "Contents/Resources/Service/eh800.js").is_file():
        raise ValueError("Service Pro Studio with the EH-800 view required")
    doc, license_text = convert(wheel)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        app = Path(tmp) / "NIBE.app"
        subprocess.run(["ditto", source, app], check=True)
        contents = app / "Contents"
        root = contents / "Resources/Service"
        info = contents / "Info.plist"
        plist = plistlib.loads(info.read_bytes())
        plist.update(CFBundleName=NAME, CFBundleDisplayName=NAME, CFBundleIdentifier="org.openhvac.servicepro.nibe")
        info.write_bytes(plistlib.dumps(plist))
        if swift:
            work = Path(tmp) / "swift"
            shutil.copytree(swift, work)
            main = work / "OpenHVACApp.swift"
            main.write_text(service_first(main.read_text(encoding="utf-8")), encoding="utf-8")
            subprocess.run(["swiftc", "-parse-as-library", *sorted(work.glob("*.swift")),
                            "-o", contents / "MacOS" / plist["CFBundleExecutable"]], check=True)
        for name in FILES:
            shutil.copy2(HERE / name, root / name)
        (root / "nibe_f1345.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")),
                                             encoding="utf-8")
        if license_text:
            (root / "nibe_map_LICENSE.txt").write_text(license_text, encoding="utf-8")
        patch(root)
        for path in root.rglob("__pycache__"):
            shutil.rmtree(path)
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        app.rename(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="OpenHVAC Service Pro Studio.app")
    p.add_argument("output", type=Path, help="new .app path")
    p.add_argument("wheel", type=Path, help="nibe 2.25.0 wheel or unpacked package directory")
    p.add_argument("--swift", type=Path, help="Matching Studio macos source folder to launch the service window first")
    args = p.parse_args()
    install(args.source, args.output, args.wheel, args.swift)
