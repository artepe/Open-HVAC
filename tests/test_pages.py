"""Script syntax of the browser pages, and the file that two of them share."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
NODE = shutil.which("node")
INLINE = re.compile(r"<script>(.*?)</script>", re.S)


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
@pytest.mark.parametrize("page", [str(p.relative_to(TOOLS)) for p in sorted(TOOLS.rglob("*"))
                                  if p.suffix in (".js", ".html")])
def test_script_syntax(page, tmp_path):
    text = (TOOLS / page).read_text(encoding="utf-8")
    for script in [text] if page.endswith(".js") else INLINE.findall(text):
        path = tmp_path / "script.js"
        path.write_text(script, encoding="utf-8")
        result = subprocess.run([NODE, "--check", path], capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr


def test_display_code_is_the_same_in_both_eh203_pages():
    panel = (TOOLS / "eh203_panel/lcd.js").read_text(encoding="utf-8")
    assert (TOOLS / "service_pro/service/eh203-lcd.js").read_text(encoding="utf-8") == panel
