"""Offline checks for the Ouflex console tool, using pseudo-terminals. No hardware needed.

The boot text is synthetic: it follows U-Boot and Linux message formats and is not a capture.
"""
import json
import os
import plistlib
import pty
import tempfile
import threading
import time
import tty
import unittest
from pathlib import Path

from tools.ouflex_console import console as c

BOOT_A = b"""U-Boot 1.1.6 (Jan  1 2015 - 00:00:00)\r
DataFlash:AT45DB321\r
Hit any key to stop autoboot:  0 \r
Linux version 2.6.38.8 (builder@host) (gcc version 4.8.3) #1\r
CPU: ARM920T [41129200] revision 0 (ARMv4T), cr=c0007177\r
Machine: Atmel AT91RM9200-EK\r
Kernel command line: ubi.mtd=ubi root=ubi0:rootfs1 rootfstype=ubifs console=ttyS0,115200 mem=64M\r
ttyS0 at MMIO 0xfefff200 (irq = 1) is a ATMEL_SERIAL\r
eth0: Link now 100-FullDuplex (02:00:00:00:00:01) 192.0.2.7\r
UBIFS: mounted UBI device 0, volume 0, name "rootfs1"\r
\r
controller login: """


def facts(result, name):
    return [f["value"] for f in result["observed"] if f["fact"] == name]


class Analysis(unittest.TestCase):
    def test_ouflex_a_boot(self):
        r = c.analyze(BOOT_A)
        self.assertEqual(facts(r, "bootloader"), ["U-Boot 1.1.6"])
        self.assertEqual(facts(r, "dataflash"), ["AT45DB321"])
        self.assertEqual(facts(r, "kernel"), ["2.6.38.8"])
        self.assertEqual(facts(r, "cpu"), ["ARM920T"])
        self.assertEqual(facts(r, "soc"), ["AT91RM9200"])
        self.assertEqual(r["state"], "login-prompt")
        self.assertEqual([i["claim"] for i in r["inferred"]], ["Ouflex A generation"])

    def test_legacy_boot(self):
        r = c.analyze(b"U-Boot 1.1.6\nLinux version 2.6.38 (a@b) (gcc version 4.0.0) #54\n"
                      b"JFFS2 version 2.2. (NAND)\n/ # ")
        self.assertEqual(r["state"], "shell-prompt")
        self.assertEqual([i["claim"] for i in r["inferred"]], ["Legacy Ouflex generation"])

    def test_report_has_no_addresses(self):
        text = c.report(c.analyze(BOOT_A))
        self.assertNotIn("02:00:00:00:00:01", text)
        self.assertNotIn("192.0.2.7", text)

    def test_unusable_input(self):
        self.assertEqual(c.analyze(b"")["state"], "silent")
        self.assertEqual(c.analyze(bytes(range(128, 256)) * 4)["state"], "unreadable")
        self.assertEqual(c.analyze(b"U-Boot 1.1.6\r\nU-Boot> ")["state"], "u-boot-prompt")


class Detection(unittest.TestCase):
    def test_plist(self):
        data = plistlib.dumps({"IORegistryEntryChildren": [
            {"idVendor": 0x0403, "idProduct": 0x6001, "locationID": 1}]})
        self.assertEqual(c.usb_from_plist(data)[0]["vid"], 0x0403)
        self.assertEqual(c.usb_from_plist(b""), [])

    def test_classify(self):
        def device(vid, pid, location=1):
            return {"vid": vid, "pid": pid, "product": "", "vendor": "", "class": 0, "location": location}
        empty = {"usb": [], "ports": []}
        self.assertEqual(c.classify(empty)["kind"], "no-enumeration")
        for ids, kind in (((0x0403, 0x6001), "usb-serial-bridge"), ((0x2764, 0x1770), "ouman-service"),
                          ((0x1234, 1), "usb-other")):
            change = c.difference(empty, {"usb": [device(*ids)], "ports": []})
            self.assertEqual(c.classify(change)["kind"], kind)
        # A second identical adapter in another socket is still a new device.
        change = c.difference({"usb": [device(1, 2)], "ports": []},
                              {"usb": [device(1, 2), device(1, 2, 2)], "ports": []})
        self.assertEqual(len(change["usb"]), 1)


class Port(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_port_cannot_transmit(self):
        fd = c.open_port(self.path)
        self.addCleanup(os.close, fd)
        with self.assertRaises(OSError):
            os.write(fd, b"x")

    def test_listen_saves_exact_bytes_and_sends_nothing(self):
        timer = threading.Timer(0.3, os.write, (self.master, BOOT_A))
        timer.start()
        folder, session = c.listen(self.path, self.root, seconds=1.2)
        timer.join()
        self.assertEqual((folder / "console.raw").read_bytes(), BOOT_A)
        self.assertEqual(session["received_bytes"], len(BOOT_A))
        chunks = [json.loads(line) for line in (folder / "console.jsonl").read_text().splitlines()]
        self.assertEqual(b"".join(bytes.fromhex(e["hex"]) for e in chunks if e["event"] == "rx"), BOOT_A)
        os.set_blocking(self.master, False)
        with self.assertRaises(BlockingIOError):  # no echo, no reply
            os.read(self.master, 100)


class FakeShell(c.Shell):
    """Shell on canned replies. `sent` holds every transmitted line."""

    def __init__(self, passive, replies):
        self.passive, self.replies, self.sent = passive, replies, []

    def _until(self, done, timeout):
        if not self.sent:
            return self.passive
        return self.replies.get(self.sent[-1], "")

    def _send(self, line):
        if line and line not in c.COMMANDS:
            raise PermissionError(line)
        self.sent.append(line)


class Inspection(unittest.TestCase):
    def test_nothing_is_sent_while_booting(self):
        for text in ("U-Boot 1.1.6", "Hit any key to stop autoboot:  3", "\b\b\b 2", "Linux version 2.6.38"):
            s = FakeShell(text, {})
            with self.assertRaises(c.ConsoleError):
                s.attach()
            self.assertEqual(s.sent, [])

    def test_stops_at_other_prompts(self):
        for reply in ("\r\nU-Boot> ", "\r\n=> ", "\r\nhost login: ", "\r\nPassword: ", "noise"):
            s = FakeShell("", {"": reply})
            with self.assertRaises(c.ConsoleError):
                s.attach()
            self.assertEqual(s.sent, [""])

    def test_run_strips_echo_and_prompt(self):
        s = FakeShell("", {"": "\r\n/ # ", "ps": "ps\r\n  1 root init\r\n/ # "})
        s.attach()
        self.assertEqual(s.run("ps"), "  1 root init")

    def test_allow_list(self):
        s = c.Shell(-1)
        for bad in ("reboot", "ps; reboot", "ps\rreboot", "cat /etc/passwd", "fw_setenv a b"):
            with self.assertRaises(PermissionError):
                s._send(bad)
        for command in c.COMMANDS:
            self.assertNotRegex(command, r"[;|&>`$\r\n]")

    def test_full_session_on_a_terminal(self):
        master, slave = pty.openpty()
        tty.setraw(slave)
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fd = c.open_port(os.ttyname(slave), write=True)
        self.addCleanup(os.close, fd)

        def controller():
            for _ in range(2):
                line = b""
                while not line.endswith(b"\r"):
                    line += os.read(master, 1)
                os.write(master, line + b"\n")
                if line != b"\r":
                    os.write(master, b"Linux version 2.6.38\r\n")
                    time.sleep(0.05)
                os.write(master, b"/ # ")
        thread = threading.Thread(target=controller, daemon=True)
        thread.start()
        shell = c.Shell(fd)
        shell._send("")
        self.assertRegex(shell._until(c.SHELL_PROMPT.search, 3), c.SHELL_PROMPT)
        self.assertEqual(shell.run("cat /proc/version", 3), "Linux version 2.6.38")
        thread.join(3)


if __name__ == "__main__":
    unittest.main()
