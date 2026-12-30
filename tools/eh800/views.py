"""Generate self-contained Finnish and English pages with the website's translation markers."""
import json
from pathlib import Path
import re


def write_views(template: str, folder: Path, finnish: str, english: str, data):
    text = Path(__file__).with_name(template).read_text("utf-8")
    if text.count("/*DATA*/null") != 1:
        raise ValueError(f"Missing or ambiguous data slot in {template}")
    # Render trusted template text first. Imported display strings may contain
    # translation delimiters, HTML tags or JS syntax and must remain plain data.
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    for filename, variant in ((finnish, 1), (english, 2)):
        html = re.sub(r"\{\{([^{}|]+)\|([^{}|]+)\}\}", lambda m: m[variant], text)
        if "{{" in html:
            raise ValueError(f"Incomplete translation in {template}")
        (folder / filename).write_text(html.replace("/*DATA*/null", payload), "utf-8")
