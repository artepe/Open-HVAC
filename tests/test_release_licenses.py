"""Check the license, links and build metadata delivered in every package."""
from hashlib import sha256
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

from tools.release import build_releases
from tools.release.build_releases import COMPONENTS, RELATIVE_LINK, build, relink, tracked


ROOT = Path(__file__).resolve().parents[1]


def test_mit_license():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License\n\nCopyright (c) ")
    assert re.fullmatch(r"Copyright \(c\) \d{4} \S.*", license_text.splitlines()[2])
    assert "and/or sell copies of the Software" in " ".join(license_text.split())
    for name in ("README.md", "CONTRIBUTING.md", "docs/EH800B_USB.md", "tools/release/hacs/README.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "[MIT License](" in text, name
        for retired in ("noncommercial", "CLA.md", "source-available", "may not sell"):
            assert retired.lower() not in text.lower(), (name, retired)


@pytest.mark.parametrize("name", sorted(COMPONENTS))
def test_release_license(name, tmp_path):
    files = tracked()
    archive = build(name, tmp_path, files)
    first = sha256(archive.read_bytes()).digest()
    assert sha256(build(name, tmp_path, files).read_bytes()).digest() == first
    with ZipFile(archive) as package:
        key = f"{archive.stem}/LICENSE"
        assert package.namelist().count(key) == 1
        assert package.read(key) == (ROOT / "LICENSE").read_bytes()
        readme = package.read(f"{archive.stem}/README.md").decode("utf-8")
        assert "[MIT License](LICENSE)" in readme
        assert "(../LICENSE)" not in readme
        assert package.testzip() is None
        names = package.namelist()
        metadata = f"{archive.stem}/BUILD.json"
        manifest = json.loads(package.read(metadata))
        assert manifest["component"] == name
        assert manifest["version"] == COMPONENTS[name][0]
        assert manifest["sha256"] == {
            path.removeprefix(archive.stem + "/"): sha256(package.read(path)).hexdigest()
            for path in names if path != metadata
        }
        for page in (n for n in names if n.endswith(".md")):
            for link in RELATIVE_LINK.findall(package.read(page).decode("utf-8")):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(page), link))
                assert any(n == target or n.startswith(target + "/") for n in names), (page, link)
        package.extractall(tmp_path)
    checker = tmp_path / archive.stem / "check_package.py"
    result = subprocess.run([sys.executable, "-I", "-S", str(checker)], cwd=tmp_path,
                            capture_output=True, text=True, check=True)
    assert f"{len(names) - 1} matched" in result.stdout


def demo_sources(root):
    files = ["driver.py", "guide.md", "LICENSE", "tools/release/check_package.py"]
    for path in files:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("example")
    return files


def test_build_revision_and_reproducibility(tmp_path, monkeypatch):
    monkeypatch.setattr(build_releases, "ROOT", tmp_path)
    monkeypatch.setitem(COMPONENTS, "demo", ("1", "guide.md", ["driver.py"]))
    files = demo_sources(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    def metadata():
        archive = build("demo", tmp_path, files)
        with ZipFile(archive) as package:
            return json.loads(package.read(f"{archive.stem}/BUILD.json")), archive.read_bytes()

    exported, _ = metadata()
    assert exported["commit"] is None and exported["tracked_dirty"] is None
    with pytest.raises(SystemExit, match="Git checkout"):
        tracked()

    git("init", "-q")
    git("add", *files)
    git("-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "--no-gpg-sign", "-qm", "Initial")
    clean, first = metadata()
    assert clean["commit"] == git("rev-parse", "HEAD")
    assert clean["tracked_dirty"] is False
    assert metadata()[1] == first
    (tmp_path / "driver.py").write_text("changed")
    dirty, _ = metadata()
    assert dirty["commit"] == clean["commit"] and dirty["tracked_dirty"] is True
    assert dirty["sha256"]["driver.py"] != clean["sha256"]["driver.py"]
    git("add", "driver.py")
    assert metadata()[0] == dirty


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


def test_failed_build_preserves_previous_package(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.setattr(build_releases, "ROOT", root)
    monkeypatch.setitem(COMPONENTS, "demo", ("1", "guide.md", ["driver.py"]))
    files = demo_sources(root)
    archive = build("demo", tmp_path, files)
    previous = archive.read_bytes()
    (root / "guide.md").unlink()
    with pytest.raises(ValueError, match="regular file"):
        build("demo", tmp_path, files)
    assert archive.read_bytes() == previous
    assert set(tmp_path.iterdir()) == {root, archive}


def test_builder_rejects_symlink_before_reading_data(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.setattr(build_releases, "ROOT", root)
    private = tmp_path / "private.txt"
    private.write_text("test data")
    (root / "driver.py").symlink_to(private)
    with pytest.raises(ValueError, match="regular file"):
        build_releases.source_bytes("driver.py")
    with pytest.raises(ValueError, match="regular file"):
        build_releases.source_bytes("../private.txt")
