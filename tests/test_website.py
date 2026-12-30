"""Verify the standalone showcase without network access or hardware."""
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from website.build import ROOT, build


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id":
                assert value not in self.ids
                self.ids.add(value)
            if name in {"href", "src"}:
                self.urls.add(value)
                if tag != "a":
                    assert not urlsplit(value).netloc, value


def test_standalone_website(tmp_path):
    build(tmp_path)
    assert (tmp_path / "en.html").read_bytes() == (tmp_path / "index.html").read_bytes()
    for lang, name in (("en", "index.html"), ("fi", "fi.html")):
        html = (tmp_path / name).read_text(encoding="utf-8")
        assert f'<html lang="{lang}">' in html
        assert html.count('aria-current="page"') == 1
        assert f'href="{name}" aria-current="page"' in html
        assert f'rel="canonical" href="{name}"' in html
        assert 'hreflang="en" href="index.html"' in html
        assert 'hreflang="fi" href="fi.html"' in html
        refs = References()
        refs.feed(html)
        assert "Service-Desk.html" in refs.urls
        assert "Recorded-Visit.html" in refs.urls
        assert ("https://my.home-assistant.io/redirect/marketplace_repository/"
                "?owner=artepe&repository=open-hvac-marketplace&category=integration") in refs.urls
        for url in refs.urls:
            target = urlsplit(url)
            if target.netloc == "github.com":
                for prefix in ("/artepe/Open-HVAC/blob/main/", "/artepe/Open-HVAC/tree/main/"):
                    if target.path.startswith(prefix):
                        assert (ROOT / target.path.removeprefix(prefix)).exists(), url
            elif not target.netloc:
                if target.path:
                    assert (tmp_path / target.path).is_file(), url
                if target.fragment:
                    assert target.fragment in refs.ids, url

    assets = tmp_path / "assets"
    css = (assets / "site.css").read_text(encoding="utf-8")
    for url in re.findall(r"url\(([^)]+)\)", css):
        assert (assets / url).is_file(), url
    demo = (tmp_path / "Service-Desk.html").read_text(encoding="utf-8")
    assert '<open-hvac-desk mode="demo">' in demo
    assert "<script src=" not in demo
    assert (ROOT / "tools/service_desk/demo.js").read_text(encoding="utf-8") in demo
    visit = (tmp_path / "Recorded-Visit.html").read_text(encoding="utf-8")
    assert '<open-hvac-desk mode="saved">' in visit
    assert "<script src=" not in visit
    assert visit.count('"simulated":true') == 3
