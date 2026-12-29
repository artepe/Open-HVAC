"""The Ouflex application loader against a simulated controller. No hardware, no waiting."""
import contextlib
import io
import json
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent

# The loader needs the repository's own outool. test_ouflex_display_editor leaves a stub with the same
# name in sys.modules, so put that aside for the import and leave everything as it was.
_stubs = {name: sys.modules.pop(name, None) for name in ("outool", "outool.rpc")}
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2])]
try:
    import ouflex_loader as loader
finally:
    del sys.path[:2]
    for _name, _module in _stubs.items():
        sys.modules.pop(_name, None)
        if _module is not None:
            sys.modules[_name] = _module

def obj(oid, name, extra=b""):
    return (f"!75~N:0;\n{{0;\n#{oid};\n!77~I:0;\n{{0;\n#{name};\n"
            f"!79~O:0;\n{{0;\n#{oid >> 22};\n").encode() + extra


def fixture_tree(name, unit):
    model = loader.model
    root = model.ET.Element("applications")
    names = ["basicobjects", "Heating", "Or2"] if name == "Heating" else [name]
    model.ET.SubElement(root, "number_of_applications").text = str(len(names))
    programs = {}
    for i, group in enumerate(names):
        oid = 67436544 + i
        programs[f"objects/basicobjects/programobjects/Object{oid}"] = obj(oid, group)
        if group != name:
            model.ET.SubElement(root, "application", name=group, priority="0", execution_interval="1000",
                                number_of_primitives="0")
    app = model.ET.SubElement(root, "application", name=name, priority="0", execution_interval="1000",
                              number_of_primitives="1")
    model.ET.SubElement(app, "primitive", name=name + ".Test", filename="libTest", number_of_pins="0")
    root[:] = [root[0]] + sorted(root[1:], key=lambda x: names.index(x.get("name")))
    return {
        model.XML: model.xml_bytes(root),
        model.BOARD: b"Header;OUMANIO;0000;\n",
        model.MAP: b"Header;0000;\n",
        "configurations/modbus/DUMMY.txt": b"Header;DUMMY;0000;\n",
        "configurations/modbus2/DUMMY.txt": b"Header;DUMMY;0000;\n",
        loader.ETHERNET: obj(562888704, name),
        "objects/basicobjects/configurationobjects/Object592248832":
            obj(model.UNIT, "Bus", b"!677~A:0;\n{0;\n#" + str(unit).encode() + b";\n"),
        **programs,
        "primitivetypes/libTest.so": b"\x7fELF\x01\x01" + b"\0" * 12 + b"\x28\x00",
        "logs/log.txt": b"",
    }


OLD = fixture_tree("Old", 9)
NEW = fixture_tree("Heating", 1)


def write_tree(root, files):
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    return root


def unzip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n[len("Device/"):]: z.read(n) for n in z.namelist() if not n.endswith("/")}


GOOD = b"--- MASTER INIT SUCCEEDED! ---\n"
BAD = b"System initialization failed! ERROR CODE 1\n"
NO_IO = b"IOSTACK: HandleInitValues: IO board configure failed!\n"


class Controller:
    """Stands in for LoaderClient. It has its own clock, update thread and start-up log.

    starts lists what the control program logs at each start after the exchange, and afterwards what
    it adds nine seconds later. The controller restarts itself between two starts.
    """

    host = "192.0.2.10"

    def __init__(self, status=0, bad_unpack=False, starts=(GOOD,), unreadable=None, afterwards=b""):
        self.status, self.bad_unpack, self.starts = status, bad_unpack, starts
        self.unreadable, self.online, self.afterwards = unreadable, True, afterwards
        self.files, self.sent, self.plan, self.now = dict(OLD), [], [], 0.0
        self.log, self.update_log, self.port = b"1:00 start\n" + GOOD, b"", 700
        self.before_send = lambda: None

    # the clock, in place of the time module
    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        while self.plan and self.plan[0][0] <= self.now:
            self.plan.pop(0)[1]()

    def exchange(self, package):
        self.update_log = b"1:30 05 Starting application update!\n"
        if self.bad_unpack:
            self.update_log += b"1:30 40 Old application restored. No change was made!\n"
        else:
            self.files = unzip(package)

    def start(self, number):
        self.online, self.log = True, b"2:%02d start\n" % number

    def send_package(self, data):
        self.before_send()
        self.sent.append(data)
        if not self.status:
            self.plan.append((40, lambda: self.exchange(data)))
            for number, outcome in enumerate(self.starts):
                begin = 42 + 95 * number
                self.plan += [(begin, lambda n=number: self.start(n)),
                              (begin + 55, lambda text=outcome: self.__dict__.update(log=self.log + text)),
                              (begin + 60, lambda text=outcome: self.__dict__.update(online=bool(text))),
                              (begin + 64, lambda: self.__dict__.update(log=self.log + self.afterwards))]
        return self.status

    def list_dir(self, path):
        if path == self.unreadable:
            raise TimeoutError("RPC deadline")
        base, found = path[len(loader.DEVICE_ROOT) + 1:] + "/", {}
        for rel in self.files:
            if rel.startswith(base):
                name, _, rest = rel[len(base):].partition("/")
                found[name] = 1 if rest else 2
        return [dict(kind=kind, name=name) for name, kind in found.items()]

    def download_file(self, path):
        if not self.online:
            raise ConnectionRefusedError("restarting")
        logs = {loader.START_LOG: self.log, loader.UPDATE_LOG: self.update_log}
        logs.update({"/root/ftproot/deviceversion.txt": b"2.3.3",
                     "/root/fwversion/firmwareversion.txt": b"1.0.10",
                     loader.DEVICE_ROOT + "/version/swversion.txt": b"1.8.6"})
        if path in logs:
            return logs[path]
        try:
            return self.files[path[len(loader.DEVICE_ROOT) + 1:]]
        except KeyError:
            raise ValueError(f"the controller did not return {path}") from None


class TempCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)


class PackageTest(TempCase):
    def build(self, files=NEW, **options):
        return loader.build_package(write_tree(self.tmp / "Device", files), **options)

    def test_folders_the_platform_opens_are_there_even_when_empty(self):
        data, _ = self.build()
        names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
        for app in ("Heating", "Or2", "basicobjects"):  # Or2 has no objects at all
            for category in ("", "objects/", "alarmobjects/", "shadowobjects/", "shadowobjects/realobjects/"):
                self.assertIn(f"Device/objects/{app}/{category}", names)
        for category in ("configurationobjects/first/", "fileobjects/", "processobjects/", "programobjects/"):
            self.assertIn(f"Device/objects/basicobjects/{category}", names)
        for folder in ("Device/objects/deviceobject/", "Device/logs/"):
            self.assertIn(folder, names)

    def test_modes_are_0755_for_folders_and_0644_for_files(self):
        data, _ = self.build()
        for info in zipfile.ZipFile(io.BytesIO(data)).infolist():
            self.assertEqual(info.external_attr >> 16 & 0o777, 0o755 if info.is_dir() else 0o644)

    def test_the_controllers_address_replaces_the_packages(self):
        data, report = self.build(keep_ethernet=b"kept")
        self.assertTrue(report["keeps_address"])
        self.assertEqual(unzip(data)[loader.ETHERNET], b"kept")

    def test_platform_files_and_hidden_files_are_left_out(self):
        extra = {"bin/platform": b"ELF", "objects/.DS_Store": b"junk"}
        data, report = self.build({**NEW, **extra})
        self.assertEqual(unzip(data), NEW)
        self.assertEqual(report["ignored"], ["bin", "objects/.DS_Store"])

    def test_an_incomplete_folder_is_refused(self):
        for missing in ("configurations/", "objects/", "primitivetypes/"):
            with self.subTest(missing), tempfile.TemporaryDirectory() as folder:
                tree = {rel: data for rel, data in NEW.items() if not rel.startswith(missing)}
                with self.assertRaisesRegex(ValueError, missing):
                    loader.build_package(write_tree(Path(folder), tree))


    def test_an_io_list_from_another_application_is_refused(self):
        path, point = "configurations/ioextensionbus/BaseCard.txt", "objects/basicobjects/processobjects/Object851968"
        tree = {**NEW, path: b"#<object id>\r\nHeader;OUMANIO;0035\r\n851968;0099\r\n851981;0099\r\n", point: b"UI 1"}
        with self.assertRaisesRegex(ValueError, "BaseCard.txt belongs to another application.* 851981$"):
            self.build(tree)
        self.build({**tree, point.replace("851968", "851981"): b"UI 14"})

    def test_a_draft_without_the_settings_of_a_controller_is_refused(self):
        self.build({**NEW, loader.DEVICE_OBJECT: obj(33554538, "Ouflex")})
        with self.assertRaisesRegex(ValueError, "is a draft"):
            self.build({**NEW, loader.DEVICE_OBJECT: obj(33554538, "Draft")})


class DeployTest(TempCase):
    def deploy(self, controller):
        write_tree(self.tmp / "Device", NEW)
        with mock.patch.object(loader, "time", controller):
            plan, _, _ = loader.prepare(controller, self.tmp / "Device", self.tmp / "review")
            return loader.deploy(controller, self.tmp / "Device", self.tmp / "backup", approved=plan)

    def saved(self):
        root = self.tmp / "backup"
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def test_an_empty_display_text_is_refused_except_in_a_backup(self):
        path = "objects/basicobjects/processobjects/" + loader.model.AV
        faulty = bytearray(loader.model.Record.setting(9240832, b"Test.A", 1, b"A").raw)
        faulty[508:636] = bytes(128)
        controller, said = Controller(), []
        bad = write_tree(self.tmp / "Bad", {**NEW, path: bytes(faulty)})
        with self.assertRaisesRegex(ValueError, "9240832.*empty display text"):
            loader.prepare(controller, bad, self.tmp / "review")
        controller.files[path] = bytes(faulty)
        loader.prepare(controller, write_tree(self.tmp / "Device", NEW), self.tmp / "old")
        controller.files = dict(NEW)
        loader.prepare(controller, self.tmp / "old", self.tmp / "restore", said.append)
        self.assertIn("1 values with an empty display text", " ".join(said))
        self.assertEqual(controller.sent, [])

    def test_prepare_is_read_only_and_compares_units(self):
        controller = Controller()
        plan, _, _ = loader.prepare(controller, write_tree(self.tmp / "Device", NEW), self.tmp / "review")
        self.assertEqual(controller.sent, [])
        self.assertEqual((plan["modbus"]["unit_before"], plan["modbus"]["unit_after"]), (9, 1))
        self.assertEqual(plan["backup"]["hashes"], loader.model.manifest(OLD))
        self.assertFalse(plan["rollback"]["automatic"])
        self.assertEqual(json.loads(Path(plan["plan"]).read_text()), plan)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(loader.main(["verify-backup", plan["plan"]]), 0)
        (self.tmp / "review" / loader.ETHERNET).write_bytes(obj(562888704, "Modified"))
        with self.assertRaisesRegex(ValueError, "changed"):
            loader.prepare(controller, self.tmp / "review", self.tmp / "bad")
        with self.assertRaisesRegex(ValueError, "changed"):
            loader.verify_backup(self.tmp / "review", plan["backup"]["hashes"])

    def test_unknown_profile_aborts_before_upload(self):
        controller = Controller()
        with mock.patch.object(loader, "identify", return_value={"device": "2.3.3"}):
            with self.assertRaisesRegex(ValueError, "unsupported version"):
                self.deploy(controller)
        self.assertEqual(controller.sent, [])

    def test_changed_files_are_not_approved(self):
        controller = Controller()
        device = write_tree(self.tmp / "Device", NEW)
        plan = loader.prepare(controller, device, self.tmp / "review")[0]
        (device / "logs/log.txt").write_bytes(b"not reviewed")
        with self.assertRaisesRegex(ValueError, "reviewed deployment"):
            loader.deploy(controller, device, self.tmp / "backup", approved=plan)
        self.assertEqual(controller.sent, [])

    def test_missing_dependency(self):
        controller = Controller()
        for path, data in [("primitivetypes/libTest.so", b"bad"),
                           (loader.model.MAP, b"Header;0001;\n1;0;0;0;0;1;3;0;85;1;0\n"),
                           (loader.model.XML, NEW[loader.model.XML].replace(b'number_of_pins="0"',
                                                                            b'number_of_pins="1"'))]:
            with self.subTest(path), self.assertRaises(ValueError):
                loader.prepare(controller, write_tree(self.tmp / "Device", {**NEW, path: data}),
                               self.tmp / "backup")
        self.assertEqual(controller.sent, [])

    def test_non_log_difference_requires_review(self):
        controller = Controller()
        exchange = controller.exchange

        def change(data):
            exchange(data)
            controller.files[loader.ETHERNET] = obj(562888704, "Different")

        controller.exchange = change
        report = self.deploy(controller)
        self.assertFalse(report["ok"])
        self.assertEqual(report["readback"]["changed"], [loader.ETHERNET])
        self.assertEqual(len(controller.sent), 1)

    def test_a_start_changes_the_counter_of_the_device_object(self):
        def device(starts, extra=b""):
            rows = b"".join(b"{%d;\n#%d;\n" % (i, n) for i, n in enumerate([*range(starts, 0, -1), 0xFFFFFFFF]))
            return obj(33554538, "Device", extra + b"!154~N:%d;\n" % (starts + 1) + rows)

        path = loader.DEVICE_OBJECT
        for after, ok, counted in ((device(4), True, 1), (device(5), True, 2), (device(2), False, -1),
                                   (device(4, b"!12~I:0;\n{0;\n#other;\n"), False, None)):
            with self.subTest(counted=counted), tempfile.TemporaryDirectory() as folder:
                controller, self.tmp = Controller(), Path(folder)
                controller.files[path] = device(9)
                exchange = controller.exchange
                controller.exchange = lambda data: (exchange(data), controller.files.update({path: after}))
                with mock.patch.dict(NEW, {path: device(3)}):
                    report = self.deploy(controller)
                self.assertEqual((report["ok"], report["readback"].get("starts")), (ok, counted), report.get("message"))
                self.assertEqual(report["backup"]["starts"], 9)

    def test_an_object_that_is_being_saved_is_waited_for(self):
        for looks, ok in ((2, True), (99, False)):
            with self.subTest(looks=looks), tempfile.TemporaryDirectory() as folder:
                controller, self.tmp = Controller(), Path(folder)
                exchange, listing = controller.exchange, controller.list_dir

                def list_dir(path):
                    entries = listing(path)
                    if controller.looks and path.endswith("/configurationobjects"):
                        controller.looks -= 1
                        entries.append(dict(kind=2, name="Object562888704.ofh"))
                    return entries

                controller.looks, controller.list_dir = 0, list_dir
                controller.exchange = lambda data: (exchange(data), setattr(controller, "looks", looks))
                report = self.deploy(controller)
                self.assertEqual(report["ok"], ok, report.get("message"))
                if not ok:
                    self.assertIn("still writing", report["message"])

    def test_a_complete_backup_exists_before_the_package_is_sent(self):
        controller, seen = Controller(), []
        controller.before_send = lambda: seen.append(self.saved())
        self.deploy(controller)
        self.assertEqual(seen, [OLD])

    def test_the_application_changes_and_the_address_does_not(self):
        controller = Controller()
        report = self.deploy(controller)
        self.assertTrue(report["ok"], report)
        self.assertEqual(controller.files, {**NEW, loader.ETHERNET: OLD[loader.ETHERNET]})
        self.assertEqual(len(controller.sent), 1)

    def test_the_old_start_does_not_pass_for_the_new_one(self):
        # The log of the running program already says that it started.
        controller = Controller()
        self.deploy(controller)
        self.assertGreaterEqual(controller.now, 42 + 55)

    def test_a_start_that_is_cut_short_does_not_count(self):
        controller = Controller(starts=(b"", GOOD))
        report = self.deploy(controller)
        self.assertTrue(report["ok"], report)
        self.assertGreaterEqual(controller.now, 42 + 95 + 55)
        self.assertIsNone(controller.port)  # looked up again after the restart

    def test_a_failed_start_is_not_a_success(self):
        report = self.deploy(Controller(starts=(BAD,)))
        self.assertEqual((report["ok"], report["message"]), (False, loader.FAILED))

    def test_a_start_without_the_io_board_is_not_a_success(self):
        report = self.deploy(Controller(starts=(NO_IO + GOOD + NO_IO,)))
        self.assertEqual((report["ok"], report["message"]), (False, loader.NO_IO))

    def test_io_trouble_right_after_the_start_is_noticed(self):
        report = self.deploy(Controller(afterwards=NO_IO))
        self.assertEqual((report["ok"], report["message"]), (False, loader.NO_IO))

    def test_io_trouble_that_passes_before_the_start_is_accepted(self):
        self.assertTrue(self.deploy(Controller(starts=(NO_IO + GOOD,)))["ok"])

    def test_no_start_in_time_is_not_a_success(self):
        report = self.deploy(Controller(starts=()))
        self.assertEqual((report["ok"], report["message"]), (False, loader.NO_START))

    def test_a_package_that_does_not_unpack_is_not_a_success(self):
        report = self.deploy(Controller(bad_unpack=True))
        self.assertEqual((report["ok"], report["message"]), (False, loader.OLD))
        self.assertIn("Old application restored", report["update_log"][-1])

    def test_a_refused_package_is_not_waited_for(self):
        controller = Controller(status=5)
        report = self.deploy(controller)
        self.assertEqual((report["ok"], report["message"]), (False, loader.REFUSED))
        self.assertEqual(controller.now, 0)

    def test_the_backup_can_be_sent_back(self):
        self.deploy(Controller())
        data, _ = loader.build_package(self.tmp / "backup")
        self.assertEqual(unzip(data), OLD)

    def test_a_read_error_during_the_backup_stops_before_sending(self):
        for folder in loader.APP_FOLDERS:
            with self.subTest(folder):
                controller = Controller(unreadable=f"{loader.DEVICE_ROOT}/{folder}")
                with self.assertRaises(TimeoutError):
                    self.deploy(controller)
                self.assertEqual(controller.sent, [])


class CommandLineTest(TempCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = loader.main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def test_deploy_without_yes_does_not_connect(self):
        with mock.patch.object(loader.socket, "create_connection", side_effect=AssertionError("connected")):
            code, out, err = self.run_main("deploy", "192.0.2.10", self.tmp)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Nothing was sent", err)

    def test_preview_reports_the_package(self):
        code, out, _ = self.run_main("preview", write_tree(self.tmp / "Device", NEW))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["applications"], ["basicobjects", "Heating", "Or2"])

    def test_an_unreachable_controller_gives_one_line(self):
        with mock.patch.object(loader.socket, "create_connection", side_effect=TimeoutError("timed out")):
            code, out, err = self.run_main("identify", "192.0.2.10")
        self.assertEqual((code, out, err), (1, "", "Error: timed out\n"))


class WireTest(unittest.TestCase):
    """The calls themselves, against a local socket that answers like the file server."""

    def call(self, result, action):
        seen = []

        class Server(socketserver.StreamRequestHandler):
            def handle(self):
                size = int.from_bytes(self.rfile.read(4), "big") & 0x7FFFFFFF
                request = self.rfile.read(size)
                seen.append((struct.unpack("!10I", request[:40]), request[40:]))
                answer = request[:4] + loader.words(1, 0, 0, 0, 0) + result
                self.wfile.write(loader.words(0x80000000 | len(answer)) + answer)

        with socketserver.TCPServer(("127.0.0.1", 0), Server) as server:
            threading.Thread(target=server.handle_request, daemon=True).start()
            client = loader.LoaderClient("127.0.0.1", timeout=5)
            client.port = server.server_address[1]
            value = action(client)
        (_, _, _, program, version, proc, *_), body = seen[0]
        self.assertEqual((program, version), (loader.DEVICE, 1))
        return value, proc, body

    def test_list(self):
        w, o = loader.words, loader.opaque
        result = (w(0) + o(b"/a") + w(0, 1) + w(1) + o(b"..") + w(0, 1) + w(1) + o(b"sub") + w(0, 1)
                  + w(2) + o(b"file") + w(0, 0))
        value, proc, body = self.call(result, lambda c: c.list_dir("/a"))
        self.assertEqual((proc, body), (9, o(b"/a")))
        self.assertEqual(value, [dict(kind=1, name="sub"), dict(kind=2, name="file")])

    def test_download(self):
        o = loader.opaque
        result = o(b"/a") + loader.words(1) + o(b"File") + o(b"") * 3 + o(b"content")
        value, proc, _ = self.call(result, lambda c: c.download_file("/a"))
        self.assertEqual((proc, value), (5, b"content"))

    def test_send(self):
        o = loader.opaque
        value, proc, body = self.call(loader.words(0), lambda c: c.send_package(b"zip"))
        self.assertEqual((proc, value), (4, 0))
        self.assertEqual(body, o(b"/root/ftproot/new_application/app.zip") + loader.words(1) + o(b"File") * 3
                         + o(b"1324") + o(b"zip"))

    def test_a_sent_package_without_an_answer_is_not_an_error(self):
        def listen(server):
            connection, _ = server.accept()
            with connection:
                connection.recv(4096)  # and closes without answering

        with socket.create_server(("127.0.0.1", 0)) as server:
            threading.Thread(target=listen, args=(server,), daemon=True).start()
            client = loader.LoaderClient("127.0.0.1", timeout=5)
            client.port = server.getsockname()[1]
            self.assertIsNone(client.send_package(b"zip", timeout=5))

    def test_a_package_that_never_left_is_an_error(self):
        client = loader.LoaderClient("192.0.2.10")
        client.port = 700
        with mock.patch.object(loader.socket, "create_connection", side_effect=TimeoutError("timed out")):
            with self.assertRaises(TimeoutError):
                client.send_package(b"zip")


if __name__ == "__main__":
    unittest.main()
