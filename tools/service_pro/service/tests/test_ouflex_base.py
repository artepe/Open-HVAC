"""The base of an application, made without any vendor file, and what it takes from a backup."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ouflex_base as base


def draft(language="en", **options):
    package = base.base(language, **options)
    package.block(package.group("Clock", 1000), "Clock.DateTime", "DateTime", {})
    return package


def pages(device):
    """The rows of every menu page: (target, property, label, presentation)."""
    return {oid - base.VIEW: [(int(target[1]), int(target[2]), label[0].decode(), form[0].decode()) for
                              (_, target), (_, label), (_, form) in zip(*(obj.one(n).rows for n in (211, 210, 566)))]
            for oid, obj in device.objects.items() if oid >> 22 == 29}


class BaseTest(unittest.TestCase):
    def test_a_draft_needs_no_files_and_both_languages_have_the_same_objects(self):
        english, finnish = draft().build()[1], draft("fi").build()[1]
        self.assertEqual(english.objects.keys(), finnish.objects.keys())
        self.assertEqual((english.mapping, english.board), (finnish.mapping, finnish.board))
        self.assertEqual((len(english.mapping), len(english.board), english.unit), (130, 35, 1))
        titles = [device.objects[base.VIEW + 11].scalar(28).decode() for device in (english, finnish)]
        self.assertEqual(titles, ["System settings", "Järjestelmäasetukset"])
        for device in (english, finnish):
            self.assertFalse(any("|" in label for rows in pages(device).values() for _, _, label, _ in rows))

    def test_dummy_headers_match_the_two_modbus_ports(self):
        files, device = draft().build()
        for index, (bus, port) in enumerate((("modbus", 2), ("modbus2", 3)), start=1):
            with self.subTest(bus=bus):
                header = files[f"configurations/{bus}/DUMMY.txt"].splitlines()[-1]
                self.assertEqual(header, f"Header;DUMMY;0000;00;255;{port:02d};00;DUMMY".encode())
                self.assertEqual(int(device.objects[base.BUS + index].scalar(594)), port)

    def test_every_class_has_its_own_folder(self):
        package = draft()
        for oid in (9240834, 21823746):
            package.put("setting", base.Record.setting(oid, b"One", 1, b"One"))
        package.build()
        folders = {path.split("/")[-2] for oid, path in package.paths.items() if oid >> 22 < 6}
        self.assertEqual(folders, {"processobjects"})  # the same as in the original projects

    def test_the_outputs_are_neutral(self):
        device = draft().build()[1]
        for oid in base.OUTPUTS:
            obj = device.objects[oid]
            *upper, default = [row for _, row in obj.one(87).rows]  # the sixteen priorities of the value
            self.assertEqual((float(obj.scalar(85)), obj.scalar(81), upper), (0, b"0", [[b"0"]] * 15), obj.name)
            self.assertEqual(float(default[1]), 0, obj.name)

    def test_every_page_can_be_opened_and_every_link_leads_to_a_page(self):
        device = draft().build()[1]
        rows, start, words = pages(device), 31, 32  # the two pages that the display and text messages begin from
        reached, waiting = set(), [start, words]
        while waiting:
            number = waiting.pop()
            self.assertIn(number, rows)
            if number not in reached:
                reached.add(number)
                waiting += [target - base.VIEW for target, *_ in rows[number] if target >> 22 == 29]
        self.assertEqual(reached | {0}, rows.keys())
        self.assertEqual(device.objects[base.UI].one(565).rows[0][1], [b"%d" % (base.VIEW + start)])
        self.assertEqual(device.objects[base.MESSAGES].one(565).rows[0][1], [b"%d" % (base.VIEW + words)])

    def test_the_report_names_what_nothing_uses(self):
        package = draft()
        report = base.describe(package, package.build()[1])
        self.assertTrue(report["draft"])
        self.assertEqual({entry.split()[1] for entry in report["without_reference"]},
                         {"AlarmLog", "EventLog", "SMSLog", "SystemLog", "SMSService", "tcpclient"})

    def test_mistakes_are_named(self):
        def twice(p):
            p.register(200, base.AI)

        def unknown_target(p):
            p.page(100, "Page", rows=[p.point(9240832, "Missing")])

        def unknown_pin(p):
            p.block(p.group("G", 1000), "G.Add", "Add", {"C": (base.AI, 85)})

        def same_object(p):
            p.add("I/O card", base.AI, "UI 1", texts=["UI 1"])

        def same_page(p):
            p.page(11, "Page")

        for change, message in ((twice, "register 200 is used twice"), (unknown_target, r"missing objects \[9240832\]"),
                                (unknown_pin, "Add has no pin"), (same_object, "two objects"), (same_page, "two pages")):
            with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, message):
                package = draft()
                change(package)
                package.build()
        for unit in (0, 248):
            with self.assertRaisesRegex(ValueError, "unit ID"):
                base.base(unit=unit)

    def test_the_settings_of_a_controller_come_from_its_backup(self):
        source = draft()
        for oid, prop, value in ((base.DEVICE, 77, b"Ouflex"), (base.UI, 609, b"1"), (base.UI, 608, b"text"),
                                 (base.ETHERNET, 546, b"192.0.2.7"), (base.USER + 1, 585, b"+358 0")):
            source.objects[oid].one(prop).rows[:] = [(0, [value])]
        files = source.build()[0]
        package = draft("fi", own=base.kept_objects(files), unit=5)
        device = package.build()[1]
        self.assertFalse(package.draft)
        self.assertEqual(device.objects[base.DEVICE].name, b"Ouflex")
        self.assertEqual(device.objects[base.ETHERNET].scalar(546), b"192.0.2.7")
        self.assertEqual(device.objects[base.USER + 1].scalar(585), b"+358 0")
        self.assertEqual(device.objects[base.UI].fields(every=True)[609], b"1")
        self.assertEqual(device.unit, 5)
        with self.assertRaisesRegex(ValueError, "the backup lacks"):
            base.kept_objects({path: data for path, data in files.items() if f"Object{base.USER}" not in path})


if __name__ == "__main__":
    unittest.main()
