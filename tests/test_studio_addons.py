"""The C203 and NIBE add-on installers against the Studio sources of this repository."""
from html.parser import HTMLParser
import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PRO = Path(__file__).resolve().parents[1] / "tools" / "service_pro"
TITLES = {"c203": "C203", "nibe": "NIBE"}


def installer(addon):
    """Load an add-on's build_app.py. Both add-ons use that file name."""
    folder = str(PRO / addon)
    sys.path.insert(0, folder)
    try:
        spec = importlib.util.spec_from_file_location(f"{addon}_build_app", PRO / addon / "build_app.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(folder)


class AddonTest(unittest.TestCase):
    def service_folder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name in ("index.html", "scada.js", "service.py"):
            shutil.copy2(PRO / "service" / name, root / name)
        return root

    def test_view_is_added_to_the_current_studio_service(self):
        for addon in TITLES:
            with self.subTest(addon):
                root = self.service_folder()
                installer(addon).patch(root)
                page, scada, service = ((root / n).read_text(encoding="utf-8")
                                        for n in ("index.html", "scada.js", "service.py"))
                self.assertEqual(page.count(f'<button data-page="{addon}"'), 1)
                self.assertEqual(page.count(f'<div data-workspace="{addon}"'), 1)
                self.assertEqual(page.count(f'<script src="/{addon}.js"></script>'), 1)
                self.assertIn(f"location.hash.slice(1):'{addon}'", scada)
                self.assertIn(f"'/eh800.js','/{addon}.js'", service)
                self.assertIn(f"self.path.startswith('/api/{addon}/')", service)
                compile(service, "service.py", "exec")

    def test_an_installed_view_is_not_added_twice(self):
        for addon in TITLES:
            with self.subTest(addon):
                root = self.service_folder()
                module = installer(addon)
                module.patch(root)
                with self.assertRaises(ValueError):
                    module.patch(root)

    def test_nibe_view_replaces_the_connection_that_closes_the_port(self):
        root = self.service_folder()
        installer("nibe").patch(root)
        service = (root / "service.py").read_text(encoding="utf-8")
        entry = service[service.index("class Nibe:"):].split("def __enter__(self):\n", 1)[1]
        self.assertTrue(entry.lstrip().startswith("raise RuntimeError('Use the NIBE · USB view."))
        self.assertNotIn('<option value="nibe">', (root / "index.html").read_text(encoding="utf-8"))

    def test_service_starts_without_edit_permissions(self):
        class Inputs(HTMLParser):
            def __init__(self):
                super().__init__()
                self.boxes = {}

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if tag == "input" and values.get("type") == "checkbox":
                    self.boxes[values.get("id")] = "checked" in values

        inputs = Inputs()
        inputs.feed((PRO / "service" / "index.html").read_text(encoding="utf-8"))
        inputs.feed((PRO / "service" / "eh203.html").read_text(encoding="utf-8"))
        for key in ("ehAuth", "ocAuth", "oxsAllow", "e3Writes"):
            self.assertIs(inputs.boxes.get(key), False, key)

    def test_service_window_is_declared_first(self):
        source = (PRO / "macos" / "OpenHVACApp.swift").read_text(encoding="utf-8")
        for addon, title in TITLES.items():
            with self.subTest(addon):
                text = installer(addon).service_first(source)
                service = text.index(f'Window("OpenHVAC Service Pro · {title}", id: "service")')
                studio = text.index('Window("OpenHVAC Service Pro · Ouflex Engineering Studio"')
                self.assertLess(service, studio)
                self.assertIn(".defaultLaunchBehavior(.presented)", text[service:studio])
                self.assertIn(".defaultLaunchBehavior(.suppressed)", text[studio:])


if __name__ == "__main__":
    unittest.main()
