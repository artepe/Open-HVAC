"""Build the static, self-contained Open-HVAC site from a checkout."""
import argparse
from pathlib import Path
import re
from shutil import copyfile

from tools.release.desk import page
from tools.service_desk.example import sample_visit

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parent
ASSETS = (
    "controls.webp", "service.webp", "plant.webp", "mark.svg", "site.css", "site.js",
    "oswald.woff2", "montserrat.woff2", "oswald-license.txt", "montserrat-license.txt",
)


def build(output):
    """Emit only public assets, the two translations and the synthetic demo."""
    assets = output / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ASSETS:
        copyfile(SOURCE / "assets" / name, assets / name)
    copyfile(ROOT / "docs/service-desk.png", assets / "service-desk.png")
    copyfile(ROOT / "LICENSE", output / "license.txt")

    def read(path):
        return (ROOT / path).read_bytes()

    (output / "Service-Desk.html").write_bytes(page(read))
    (output / "Recorded-Visit.html").write_bytes(page(read, sample_visit()))
    template = (SOURCE / "index.html.in").read_text(encoding="utf-8")
    for filename, variant in (("index.html", 2), ("fi.html", 1)):
        html = re.sub(r"\{\{([^{}|]+)\|([^{}|]+)\}\}", rf"\g<{variant}>", template)
        if "{{" in html or "}}" in html:
            raise ValueError(f"Incomplete translation in {filename}")
        (output / filename).write_text(html, encoding="utf-8")
    # Keep existing links to the original English page working, including offline.
    copyfile(output / "index.html", output / "en.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=ROOT / "dist/website")
    build(parser.parse_args().output)
