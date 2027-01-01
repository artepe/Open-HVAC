"""The repository for HACS holds the same integration as the Home Assistant package."""
import json
import re
import struct
from zipfile import ZipFile

import pytest

from tools.release import build_hacs
from tools.release.build_releases import build, tracked
from tools.release.check_ha import unpack

INTEGRATION = build_hacs.INTEGRATION


@pytest.fixture(scope="module")
def repository(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hacs")
    stale = folder / INTEGRATION / "removed.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    (folder / "kept.txt").write_text("not part of the integration")
    version = build_hacs.build(folder)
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
    # The manual ZIP targets older Core versions and links to the source repository.
    packaged_manifest = json.loads(released.pop("manifest.json"))
    assert packaged_manifest.pop("requirements") == ["pyserial>=3.5"]
    assert packaged_manifest == json.loads((build_hacs.ROOT / INTEGRATION / "manifest.json").read_text())
    manifest = json.loads(built.pop("manifest.json"))
    assert manifest == {
        **packaged_manifest,
        "documentation": "https://github.com/artepe/open-hvac-marketplace",
        "issue_tracker": "https://github.com/artepe/open-hvac-marketplace/issues",
    }
    assert built == released
    assert "drivers/ouman_native/eh203.py" in built
    assert [p.name for p in (folder / "custom_components").iterdir()] == ["open_hvac"]
    assert packaged_manifest["version"] == version
    assert archive.stem == f"open-hvac-home-assistant-{version}"


def test_files_that_hacs_and_home_assistant_need(repository):
    folder, _ = repository
    manifest = json.loads((folder / INTEGRATION / "manifest.json").read_text())
    assert {"domain", "documentation", "issue_tracker", "codeowners", "name", "version"} <= set(manifest)
    assert manifest["domain"] == "open_hvac"
    assert manifest["categories"] == ["climate", "hubs_protocols.building_automation"]
    assert manifest["connectivity"] == ["modbus", "network", "serial"]
    assert json.loads((folder / "hacs.json").read_text()) == {
        "name": manifest["name"], "homeassistant": "2026.11.0"}
    for name, size in ("icon.png", 256), ("icon@2x.png", 512):
        header = (folder / INTEGRATION / "brand" / name).read_bytes()[:24]
        assert header.startswith(b"\x89PNG") and struct.unpack(">II", header[16:]) == (size, size)
    readme = (folder / "README.md").read_text()
    assert f"[Report a problem]({manifest['issue_tracker']})" in readme
    config = (folder / ".github/ISSUE_TEMPLATE/config.yml").read_text()
    assert "blank_issues_enabled: true" in config
    assert not re.findall(r"\]\((?!https://|LICENSE\))", readme)  # The other files are not there.


def test_marketplace_install_links_and_validation(repository):
    folder, _ = repository
    link = ("https://my.home-assistant.io/redirect/marketplace_repository/"
            "?owner=artepe&repository=open-hvac-marketplace&category=integration")
    for guide in (folder / "README.md", build_hacs.ROOT / "README.md",
                  build_hacs.ROOT / "docs/HOME_ASSISTANT.md", build_hacs.ROOT / "docs/GETTING_STARTED.md"):
        assert link in guide.read_text()
    page = (folder / "README.md").read_text()
    before, install = page.split("<!-- ha-marketplace:exclude-start -->")
    github, after = install.split("<!-- ha-marketplace:exclude-end -->")
    assert link in github and link not in before + after
    assert "config_flow_start/?domain=open_hvac" in after
    checks = (folder / ".github/workflows/validate.yml").read_text()
    assert "hacs/action@" in checks and "category: integration" in checks
    assert "home-assistant/actions/hassfest@" in checks and "ignore:" not in checks


def test_github_release_archive(repository, tmp_path):
    folder, version = repository
    archive = tmp_path / "source.zip"
    root = f"open-hvac-marketplace-{version}"
    with ZipFile(archive, "w") as z:
        z.writestr(f"{root}/", "")
        for file in folder.rglob("*"):
            z.write(file, f"{root}/{file.relative_to(folder)}")
    unpack(archive, tmp_path / "config")
    for name in ("manifest.json", "drivers/airfi.py", "desk/desk.js"):
        assert (tmp_path / "config" / INTEGRATION / name).read_bytes() == (folder / INTEGRATION / name).read_bytes()


@pytest.mark.parametrize("name", ["root/../outside", "no-wrapper", "second-root/file"])
def test_rejects_bad_archive_paths(tmp_path, name):
    archive = tmp_path / "source.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("root/README.md", "doc")
        z.writestr(name, "bad")
    with pytest.raises(ValueError):
        unpack(archive, tmp_path / "config")
    assert not (tmp_path / "outside").exists()


def test_refuses_its_own_repository_and_another_version(tmp_path):
    for folder in build_hacs.ROOT, build_hacs.ROOT / "dist":
        with pytest.raises(SystemExit):
            build_hacs.build(folder)
    with pytest.raises(SystemExit, match="not 0.0.0"):
        build_hacs.build(tmp_path, "0.0.0")
    assert not any(tmp_path.iterdir())


def test_hacs_preserves_previous_installation_on_missing_source(tmp_path, monkeypatch):
    old = tmp_path / INTEGRATION / "old.py"
    old.parent.mkdir(parents=True)
    old.write_text("previous")
    monkeypatch.setattr(build_hacs, "contents", lambda _: [("missing.py", "new.py")])
    with pytest.raises(ValueError, match="regular file"):
        build_hacs.build(tmp_path)
    assert old.read_text() == "previous"


def test_hacs_refuses_linked_destination(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (tmp_path / "custom_components").symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="destination"):
        build_hacs.build(tmp_path)
    assert not list(other.iterdir())
