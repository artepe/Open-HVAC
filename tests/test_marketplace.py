"""The repository for the Marketplace holds the same integration as the Home Assistant package."""
import json
import re
import struct
from zipfile import ZipFile

import pytest

from tools.release import build_marketplace
from tools.release.build_releases import build, tracked

INTEGRATION = build_marketplace.INTEGRATION


@pytest.fixture(scope="module")
def repository(tmp_path_factory):
    folder = tmp_path_factory.mktemp("marketplace")
    stale = folder / INTEGRATION / "removed.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    (folder / "kept.txt").write_text("not part of the integration")
    version = build_marketplace.build(folder)
    assert not stale.exists() and (folder / "kept.txt").exists()
    return folder, version


def test_integration_is_the_released_one(repository, tmp_path):
    folder, version = repository
    archive = build("home-assistant", tmp_path, tracked())
    with ZipFile(archive) as z:
        prefix = f"{archive.stem}/{INTEGRATION}/"
        released = {n.removeprefix(prefix): z.read(n) for n in z.namelist() if n.startswith(prefix)}
    built = {str(p.relative_to(folder / INTEGRATION)): p.read_bytes()
             for p in (folder / INTEGRATION).rglob("*") if p.is_file()}
    assert built == released
    assert "drivers/ouman_native/eh203.py" in built
    assert [p.name for p in (folder / "custom_components").iterdir()] == ["open_hvac"]
    assert json.loads(built["manifest.json"])["version"] == version


def test_files_that_the_marketplace_and_home_assistant_need(repository):
    folder, _ = repository
    manifest = json.loads((folder / INTEGRATION / "manifest.json").read_text())
    assert {"domain", "documentation", "issue_tracker", "codeowners", "name", "version"} <= set(manifest)
    assert 1 <= len(manifest["categories"]) <= 3 and manifest["connectivity"]
    # An exact version could keep Home Assistant from updating the library that it shares.
    assert manifest["requirements"] == ["pyserial>=3.5"]
    assert re.fullmatch(r"\d{4}\.\d+\.\d+", json.loads((folder / "hacs.json").read_text())["homeassistant"])
    for name, size in ("icon.png", 256), ("icon@2x.png", 512):
        header = (folder / INTEGRATION / "brand" / name).read_bytes()[:24]
        assert header.startswith(b"\x89PNG") and struct.unpack(">II", header[16:]) == (size, size)
    readme = (folder / "README.md").read_text()
    assert not re.findall(r"\]\((?!https://|LICENSE\))", readme)  # The other files are not there.


def test_refuses_its_own_repository_and_another_version(tmp_path):
    for folder in build_marketplace.ROOT, build_marketplace.ROOT / "dist":
        with pytest.raises(SystemExit):
            build_marketplace.build(folder)
    with pytest.raises(SystemExit, match="not 0.0.0"):
        build_marketplace.build(tmp_path, "0.0.0")
    assert not any(tmp_path.iterdir())
