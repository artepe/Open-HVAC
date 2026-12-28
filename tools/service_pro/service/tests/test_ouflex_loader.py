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

OLD_XML = b'<applications><application name="basicobjects"/><application name="Old"/></applications>'
NEW_XML = (b'<applications><application name="basicobjects"/><application name="Heating"/>'
           b'<application name="Or2"/></applications>')
OLD = {
    "configurations/applications.xml": OLD_XML,
    "configurations/modbus/map.txt": b"map",
    "objects/Old/objects/Object1": b"\x01",
    loader.ETHERNET: b"address of this controller",
    "primitivetypes/libOld.so": b"ELF",
    "logs/log.txt": b"",
}
NEW = {
    "configurations/applications.xml": NEW_XML,
    "objects/Heating/objects/Object42": b"\x00\x01\x02\x03",
    loader.ETHERNET: b"address of another controller",
    "primitivetypes/libPid.so": b"ELF",
}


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


class DeployTest(TempCase):
    def deploy(self, controller):
        write_tree(self.tmp / "Device", NEW)
        with mock.patch.object(loader, "time", controller):
            return loader.deploy(controller, self.tmp / "Device", self.tmp / "backup")

    def saved(self):
        root = self.tmp / "backup"
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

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
