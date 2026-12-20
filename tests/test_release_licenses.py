"""Check the license and contributor agreement delivered in every package."""
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools.release.build_releases import COMPONENTS, build, tracked


ROOT = Path(__file__).resolve().parents[1]


def test_noncommercial_terms():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    cla = (ROOT / "CLA.md").read_text(encoding="utf-8")
    assert license_text.startswith("Open-HVAC Noncommercial License 1.0\n")
    assert "You must not sell, resell" in license_text
    assert "No sale or commercial licensing rights are granted." in " ".join(license_text.split())
    for name in ("README.md", "LICENSE", "CLA.md", "CONTRIBUTING.md"):
        terms = " ".join((ROOT / name).read_text(encoding="utf-8").lower().split())
        for retired in ("and/or sell copies", "including proprietary and paid licenses",
                        "commercial licensing inquiries", "distribute, sell and relicense"):
            assert retired not in terms, name
    assert "Copyright (c)" in license_text
    assert "Open-HVAC Noncommercial License 1.0" in cla
    assert "This agreement grants no one" in cla
    assert "CLA v1.1" in (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
    assert "Contributor License Agreement v1.1" in cla


@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_release_license(name, tmp_path):
    archive = build(name, tmp_path, tracked())
    with ZipFile(archive) as package:
        for filename in ("LICENSE", "CLA.md"):
            key = f"{archive.stem}/{filename}"
            assert package.namelist().count(key) == 1
            assert package.read(key) == (ROOT / filename).read_bytes()
        readme = package.read(f"{archive.stem}/README.md").decode("utf-8")
        assert "[software license](LICENSE)" in readme
        assert "[contributor agreement](CLA.md)" in readme
        assert "(../LICENSE)" not in readme
        assert package.testzip() is None


def test_eh203_panel_package_serves_every_asset(tmp_path):
    from tools.eh203_panel.__main__ import PUBLIC

    archive = build("eh203-panel", tmp_path, tracked())
    with ZipFile(archive) as package:
        names = set(package.namelist())
    for filename, _mime in PUBLIC.values():
        assert f"{archive.stem}/tools/eh203_panel/{filename}" in names, filename
