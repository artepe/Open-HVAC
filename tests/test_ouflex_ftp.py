"""FTP map download: English description first, Finnish as fallback. No network."""
import ftplib
import unittest
from unittest.mock import patch

from custom_components.ouman_ouflex import ftp_map
from tests.test_c_series_writes import OUNET


class FakeFTP:
    files = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def connect(self, *a, **kw):
        pass

    def login(self, **kw):
        pass

    def cwd(self, path):
        pass

    def retrbinary(self, cmd, callback, blocksize=8192):
        name = cmd.split(" ", 1)[1]
        if name not in self.files:
            raise ftplib.error_perm("550 not found")
        callback(self.files[name])


class FtpMap(unittest.TestCase):
    def fetch(self, files):
        FakeFTP.files = dict(files, **{"deviceversion.txt": b"2.3.3"})
        with patch.object(ftp_map.ftplib, "FTP", FakeFTP):
            return ftp_map.fetch_application_map("192.168.77.10")

    def test_prefers_english(self):
        doc = self.fetch({"ounetDescrFile_en-GB.xml": OUNET.encode(),
                          "ounetDescrFile_fi-FI.xml": OUNET.replace("Outdoor", "Ulko").encode()})
        self.assertEqual(doc["source"], "FTP /files/ounetDescrFile_en-GB.xml")
        self.assertIn("Outdoor", [p["name"] for p in doc["points"]])

    def test_falls_back_to_finnish(self):
        doc = self.fetch({"ounetDescrFile_fi-FI.xml": OUNET.encode()})
        self.assertEqual(doc["source"], "FTP /files/ounetDescrFile_fi-FI.xml")

    def test_no_description(self):
        with self.assertRaises(ftplib.error_perm):
            self.fetch({})


if __name__ == "__main__":
    unittest.main()
