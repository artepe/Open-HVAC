"""Install the C203 view into a new copy of a local Service Pro Studio app."""
import argparse
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile

from c203_map import convert

HERE=Path(__file__).resolve().parent


def edit(path,old,new):
    s=path.read_text(encoding="utf-8")
    if s.count(old)!=1:
        raise ValueError(f"Unsupported Service Pro version at {path.name}, marker {old[:36]}")
    path.write_text(s.replace(old,new),encoding="utf-8")


def patch(root):
    """Add the C203 view to a copy of the app's Service folder. Stops at the first missing marker."""
    page=root/"index.html"
    marker='<button data-page="eh800"'
    edit(page,marker,'<button data-page="c203" class="nav-primary">C203 · Modbus RTU</button>\n'+marker)
    marker='<div data-workspace="eh800" hidden>'
    edit(page,marker,(HERE/"c203.html").read_text(encoding="utf-8")+marker)
    edit(page,'<script src="/eh800.js"></script>','<script src="/eh800.js"></script><script src="/c203.js"></script>')
    edit(root/"scada.js","eh800:'Ouman EH-800","c203:'Ouman C203',eh800:'Ouman EH-800")
    launch = "location.hash.slice(1):'eh203'"
    if launch not in (root / "scada.js").read_text(encoding="utf-8"):
        launch = "location.hash.slice(1):'eh800'"
    edit(root / "scada.js", launch, "location.hash.slice(1):'c203'")
    svc=root/"service.py"
    edit(svc,"from eh800_tool import EH800","from eh800_tool import EH800\nfrom c203_rtu import Service as C203Service")
    edit(svc,"/'Application Support'/'OpenHVAC Service Pro'","/'Application Support'/'OpenHVAC Service Pro C203'")
    edit(svc,'EH800TOOL=EH800(DATA)','EH800TOOL=EH800(DATA)\nC203=C203Service(ROOT,DATA)')
    edit(svc,"'/eh800.js'","'/eh800.js','/c203.js'")
    edit(svc,"            elif self.path.startswith('/api/eh800/'):",
         "            elif self.path.startswith('/api/c203/'):r=C203.handle(self.path[len('/api/c203/'):],d)\n"
         "            elif self.path.startswith('/api/eh800/'):")
    edit(svc,"            server.server_close()","            server.server_close()\n            C203.close()")


def service_first(text):
    """Declare the service window first, because SwiftUI launches the first declared window.

    The engineering workspace stays available from its toolbar."""
    studio=text.index('        Window("OpenHVAC Service Pro · Ouflex Engineering Studio"')
    service=text.index('        Window("OpenHVAC Service Pro", id: "service")',studio)
    end=text.index("\n    }",service)
    secondary=text[studio:service].rstrip()+"\n        .defaultLaunchBehavior(.suppressed)"
    primary=text[service:end].replace(".defaultLaunchBehavior(.suppressed)",".defaultLaunchBehavior(.presented)")
    primary=primary.replace('Window("OpenHVAC Service Pro",','Window("OpenHVAC Service Pro · C203",')
    return text[:studio]+primary+"\n"+secondary+text[end:]


def install(source,output,docs,swift=None):
    if output.suffix!=".app" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new, unused output ending in .app")
    if not (source/"Contents/Resources/Service/eh800.js").is_file():
        raise ValueError("Service Pro Studio with the EH-800 view required")
    metadata=convert(docs)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        app=Path(tmp)/"C203.app"
        subprocess.run(["ditto",source,app],check=True)
        contents=app/"Contents"
        root=contents/"Resources/Service"
        info=contents/"Info.plist"
        plist=plistlib.loads(info.read_bytes())
        plist.update(CFBundleName="OpenHVAC Service Pro C203",
                     CFBundleDisplayName="OpenHVAC Service Pro C203",
                     CFBundleIdentifier="org.openhvac.servicepro.c203")
        info.write_bytes(plistlib.dumps(plist))
        if swift:
            work=Path(tmp)/"swift"
            shutil.copytree(swift,work)
            main=work/"OpenHVACApp.swift"
            main.write_text(service_first(main.read_text(encoding="utf-8")),encoding="utf-8")
            subprocess.run(["swiftc","-parse-as-library",*sorted(work.glob("*.swift")),
                            "-o",contents/"MacOS"/plist["CFBundleExecutable"]],check=True)
        for name in ("c203_rtu.py","c203_map.py","c203.js"):
            shutil.copy2(HERE/name,root/name)
        (root/"c203.json").write_text(json.dumps(metadata,ensure_ascii=False),encoding="utf-8")
        patch(root)
        for path in root.rglob("__pycache__"):
            shutil.rmtree(path)
        subprocess.run(["codesign","--force","--deep","--sign","-",app],check=True)
        subprocess.run(["codesign","--verify","--deep","--strict",app],check=True)
        app.rename(output)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("docs",type=Path)
    p.add_argument("--swift",type=Path,help="Matching Studio macos source folder to launch the service window first")
    args=p.parse_args()
    install(args.source,args.output,args.docs,args.swift)
