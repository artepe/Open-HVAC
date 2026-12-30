"""Repository-level documentation and data checks. Run offline from a Git checkout."""
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import unquote, urlsplit

from tools.release.build_releases import tracked

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^\s)]+)\)")
MAIN = re.compile(r"^https://github\.com/artepe/Open-HVAC/(?:blob|tree)/main/")


def headings(text):
    """Match simple GitHub heading anchors, including repeated section titles."""
    seen = set()
    for title in re.findall(r"^#{1,6}\s+(.+)$", text, re.M):
        title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", title)
        base = re.sub(r"[^\w -]", "", title.lower().strip()).replace(" ", "-")
        slug = base
        n = 0
        while slug in seen:
            n += 1
            slug = f"{base}-{n}"
        seen.add(slug)
    return seen


def test_local_guide_links():
    files = set(tracked())
    pages = {f: re.sub(r"^```.*?^```[^\n]*", "", (ROOT / f).read_text(encoding="utf-8"), flags=re.M | re.S)
             for f in files if f.endswith(".md")}
    anchors = {name: headings(text) for name, text in pages.items()}
    folders = {str(parent) for path in files for parent in PurePosixPath(path).parents}
    broken = []
    for source, text in pages.items():
        for link in LINK.findall(text):
            # The HACS template moves to the root of its own repository at build time.
            directory = "" if source == "tools/release/hacs/README.md" else posixpath.dirname(source)
            if MAIN.match(link):
                link = MAIN.sub("", link)
                directory = ""
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = posixpath.normpath(posixpath.join(directory, unquote(url.path))) if url.path else source
            if target in folders and url.fragment:
                target = posixpath.join(target, "README.md")
            if target not in files and target not in folders:
                broken.append((source, link))
            elif target in pages and url.fragment and unquote(url.fragment) not in anchors[target]:
                broken.append((source, link))
    assert not broken, sorted(broken)


def unique_keys(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


def reject_nonfinite(value):
    raise ValueError(f"{value} is not valid JSON")


def test_tracked_json():
    for path in tracked():
        if path.endswith(".json"):
            try:
                json.loads((ROOT / path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys,
                           parse_constant=reject_nonfinite)
            except ValueError as err:
                raise AssertionError(f"{path}: {err}") from err


# Limit the scan to high-confidence patterns. Only report locations, never matched text.
PRIVATE = {
    "home directory": re.compile(r"(?i)(?:/Users/|/home/|[A-Z]:[\\/]+Users[\\/]+)[\w.-]+[/\\]"),
    "USB identifier": re.compile(r"(?i)(?:usbserial[-_]|usbmodem)(?=[0-9a-z]*\d)[0-9a-z]{6,}\b"),
    "private key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    "access token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{28,}|github_pat_\w{22,})"),
    "MAC address": re.compile(r"(?i)\b(?!02:00:00:00:00:01\b)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b"),
}


def test_no_local_identifiers_in_tracked_text():
    findings = []
    for path in tracked():
        data = (ROOT / path).read_bytes()
        if b"\x00" in data:
            continue
        text = data.decode("utf-8", errors="replace")
        for label, pattern in PRIVATE.items():
            for match in pattern.finditer(text):
                findings.append((path, text.count("\n", 0, match.start()) + 1, label))
    assert not findings, findings
