"""Installation checks use only disposable, locally built packages."""
import json
from pathlib import Path
import shutil
import zipfile

import pytest

from tools.release.build_releases import build, tracked
from tools.release.check_package import DOMAINS, main


def extract(component, tmp_path):
    archive = build(component, tmp_path, tracked())
    with zipfile.ZipFile(archive) as source:
        source.extractall(tmp_path)
    return tmp_path / archive.stem


@pytest.mark.parametrize("component", sorted(DOMAINS))
def test_compare_installed_copy_without_reading_private_files(tmp_path, component, capsys):
    package = extract(component, tmp_path)
    domain = DOMAINS[component]
    target = tmp_path / "private site" / "custom_components" / domain
    shutil.copytree(package / "custom_components" / domain, target)
    args = ["--package", str(package), "--installed", str(target)]
    (target / "notes.txt").write_text("private label")
    (target / "__pycache__").mkdir()
    (target / "__pycache__/stale.pyc").write_bytes(b"cache")
    assert main(args) == 0
    (target / "manifest.json").unlink()
    (target / "__init__.py").write_text("private label")
    (target / "private-label.py").write_text("raise AssertionError()")
    assert main(args) == 1
    output = capsys.readouterr().out
    assert "1 missing" in output and "1 changed" in output and "1 extra code" in output
    assert "private" not in output and str(tmp_path) not in output
    assert (target / "__init__.py").read_text() == "private label"
    assert not (target / "manifest.json").exists()
    assert main([*args[:-1], str(target.parent)]) == 2


def test_incomplete_delivery_and_linked_driver_folder(tmp_path, capsys):
    package = extract("home-assistant", tmp_path)
    integration = package / "custom_components/open_hvac"
    target = tmp_path / "open_hvac"
    shutil.copytree(integration, target, ignore=shutil.ignore_patterns("drivers"))
    args = ["--package", str(package), "--installed", str(target)]
    assert main(args) == 1
    (target / "drivers").symlink_to(integration / "drivers", target_is_directory=True)
    assert main(args) == 1
    output = capsys.readouterr().out
    assert "missing" in output and "unreadable" in output and "linked folders" in output
    assert str(tmp_path) not in output
    (package / "Service-Desk.html").unlink()
    assert main(args[:2]) == 1


@pytest.mark.parametrize("entry", ["../private", "/private", "C:/private", "sub\\private", "a//b"])
def test_invalid_manifest_is_rejected_without_printing_paths(tmp_path, entry, capsys):
    checksum = "0" * 64
    hashes = dict.fromkeys(["README.md", "LICENSE", entry], checksum)
    (tmp_path / "BUILD.json").write_text(json.dumps({"component": "example", "sha256": hashes}))
    assert main(["--package", str(tmp_path)]) == 2
    assert "private" not in capsys.readouterr().out


def test_invalid_metadata_fails_without_traceback(tmp_path):
    for text in ('{"component":"a","component":"b"}', "{}", "[]", "null", "{"):
        (tmp_path / "BUILD.json").write_text(text)
        assert main(["--package", str(tmp_path)]) == 2
    assert main(["--package", str(Path(tmp_path, "missing"))]) == 2
