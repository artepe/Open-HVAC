"""Check the license and links delivered in every package."""
from pathlib import Path
import posixpath
from zipfile import ZipFile

import pytest

from tools.release.build_releases import COMPONENTS, RELATIVE_LINK, build, relink, tracked


ROOT = Path(__file__).resolve().parents[1]


def test_mit_license():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License\n\nCopyright (c) 2026 Petteri Miikkael Arte\n")
    assert "and/or sell copies of the Software" in " ".join(license_text.split())
    for name in ("README.md", "CONTRIBUTING.md", "docs/EH800B_USB.md", "tools/release/hacs/README.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "[MIT License](" in text, name
        for retired in ("noncommercial", "CLA.md", "source-available", "may not sell"):
            assert retired.lower() not in text.lower(), (name, retired)


@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_release_license(name, tmp_path):
    archive = build(name, tmp_path, tracked())
    with ZipFile(archive) as package:
        key = f"{archive.stem}/LICENSE"
        assert package.namelist().count(key) == 1
        assert package.read(key) == (ROOT / "LICENSE").read_bytes()
        readme = package.read(f"{archive.stem}/README.md").decode("utf-8")
        assert "[MIT License](LICENSE)" in readme
        assert "(../LICENSE)" not in readme
        assert package.testzip() is None
        names = package.namelist()
        for page in (n for n in names if n.endswith(".md")):
            for link in RELATIVE_LINK.findall(package.read(page).decode("utf-8")):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(page), link))
                assert any(n == target or n.startswith(target + "/") for n in names), (page, link)


def test_package_links():
    page = b"[a](USB.md) [b](../LICENSE#top) [c](../other/x.md) [d](https://e.org/f.md) [e](#g) [h](sub)"
    packed = ["docs/USB.md", "docs/sub/y.md", "LICENSE"]
    outside = b"(https://github.com/artepe/Open-HVAC/blob/main/other/x.md)"
    assert relink(page, "docs/GUIDE.md", "README.md", packed) == (
        b"[a](docs/USB.md) [b](LICENSE#top) [c]" + outside + b" [d](https://e.org/f.md) [e](#g) [h](docs/sub)")
    assert relink(page, "docs/GUIDE.md", "docs/GUIDE.md", packed) == page.replace(b"(../other/x.md)", outside)


def test_eh203_panel_package_serves_every_asset(tmp_path):
    from tools.eh203_panel.__main__ import PUBLIC

    archive = build("eh203-panel", tmp_path, tracked())
    with ZipFile(archive) as package:
        names = set(package.namelist())
    for filename, _mime in PUBLIC.values():
        assert f"{archive.stem}/tools/eh203_panel/{filename}" in names, filename
