import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))        # service/
sys.path.insert(0, str(HERE.parents[2]))    # tools/  (for outool.rpc)

import ouflex_loader as loader  # noqa: E402

APPLICATIONS = (
    '<applications>'
    '<application name="basicobjects"/>'
    '<application name="HeatingControl"/>'
    '<application name="Or2"/>'       # objectless logic glue: still needs its group dirs
    '</applications>'
)


def make_tree(root: Path):
    """A minimal but valid Device/ tree: one real object file and one primitive."""
    conf = root / "configurations"
    conf.mkdir(parents=True)
    (conf / "applications.xml").write_text(APPLICATIONS)
    obj = root / "objects" / "HeatingControl" / "objects"
    obj.mkdir(parents=True)
    (obj / "Object42").write_bytes(b"\x00\x01\x02\x03")
    prim = root / "primitivetypes"
    prim.mkdir(parents=True)
    (prim / "libOumanComponents.Pid.so").write_bytes(b"ELF-stub")


class BuildPackageTest(unittest.TestCase):
    def build(self, keep_ethernet=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Device"
            make_tree(root)
            data, report = loader.build_package(root, keep_ethernet=keep_ethernet)
        return data, report, zipfile.ZipFile(io.BytesIO(data))

    def test_report_counts_primitives_and_apps(self):
        _, report, _ = self.build()
        self.assertEqual(report["primitives"], 1)
        self.assertEqual(sorted(report["applications"]),
                         ["HeatingControl", "Or2", "basicobjects"])
        self.assertFalse(report["ethernet_preserved"])
        self.assertEqual(len(report["sha256"]), 64)

    def test_master_init_directories_are_present_even_when_empty(self):
        # MASTER INIT opens these for every application; a missing one aborts init on the device.
        _, _, z = self.build()
        names = set(z.namelist())
        for app in ("HeatingControl", "Or2", "basicobjects"):
            for cat in ("objects", "alarmobjects", "shadowobjects", "shadowobjects/realobjects"):
                self.assertIn(f"Device/objects/{app}/{cat}/", names,
                              f"missing required dir for {app}/{cat}")
        for cat in ("configurationobjects", "configurationobjects/first", "fileobjects",
                    "processobjects", "programobjects"):
            self.assertIn(f"Device/objects/basicobjects/{cat}/", names)
        self.assertIn("Device/objects/deviceobject/", names)

    def test_zip_modes_are_unix_dir_0755_file_0644(self):
        _, _, z = self.build()
        for info in z.infolist():
            mode = (info.external_attr >> 16) & 0o777
            self.assertEqual(mode, 0o755 if info.is_dir() else 0o644)

    def test_ethernet_object_is_injected_verbatim(self):
        blob = b"KEEP-THIS-ADDRESS" * 4
        _, report, z = self.build(keep_ethernet=blob)
        self.assertTrue(report["ethernet_preserved"])
        path = "Device/objects/basicobjects/configurationobjects/Object562888704"
        self.assertEqual(z.read(path), blob)

    def test_missing_applications_xml_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Device"
            (root / "objects").mkdir(parents=True)
            with self.assertRaises(ValueError):
                loader.build_package(root)


if __name__ == "__main__":
    unittest.main()
