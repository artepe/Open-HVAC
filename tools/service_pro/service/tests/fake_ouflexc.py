"""In-memory Ouflex C console that follows the behaviour decoded from the vendor runtime.

- a command line is at most 64 characters; longer lines are cut (the device would act on a
  truncated command, so the tests assert that the client never sends one)
- arguments split on spaces; one double-quoted argument may contain spaces
- SETVALUE converts its text to the property's own type; a string property takes any text
- GETVALUESTRUCT prints 'obj prop:type#flag#value#' and strings as '{size#len#text}'
- UPLOAD sends the file with XModem-CRC after the receiver asks with 'C'
"""
from ouman_usb import crc16

DIR_S203 = (
    "\r\nFile System Directory...\r\n"
    "Menus.mns                                        118.962 \r\n"
    "config.cfg                                       954.595 \r\n"
    "FI_valinta.bmp                                       454 \r\n"
    "alarm_stop.bmp                                       246 \r\n"
    "UI 3.log                                          80.010 \r\n"
    "                      5 File(s)                1.154.267 bytes\r\n"
    "                                             671.362.616 bytes free.\r\nOK\r\n")


def tokens(line):
    out, i = [], 0
    line = line[:64]
    while i < len(line):
        if line[i] == " ":
            i += 1
            continue
        if line[i] == '"':
            j = line.find('"', i + 1)
            j = len(line) if j < 0 else j
            out.append(line[i + 1:j])
            i = j + 1
        else:
            j = line.find(" ", i)
            j = len(line) if j < 0 else j
            out.append(line[i:j])
            i = j
    return out


class FakeOuflexC:
    port = "/dev/cu.usbmodem-fake"

    def __init__(self, model="S203 16M", app="3.0.10", files=None):
        self.values = {(1, 31): (10, "OuflexC"), (1, 28): (10, model), (1, 70): (10, "Ouflex S"),
                       (1, 12): (10, app), (1, 630): (10, "5.1.30")}
        self.files = files or {}
        self.sent, self.out, self.buf = [], bytearray(), b""
        self.xm = None
        self.reject_text = False

    # serial.Serial look-alike ---------------------------------------------------
    def reset_input_buffer(self):
        self.out.clear()

    def close(self):
        pass

    def read(self, n=1):
        chunk = bytes(self.out[:n])
        del self.out[:n]
        return chunk

    def write(self, data):
        if self.xm is not None:
            return self._xmodem(data)
        self.buf += data
        while b"\r" in self.buf:
            line, self.buf = self.buf.split(b"\r", 1)
            self._command(line.decode("cp1252"))
        return len(data)

    # console ----------------------------------------------------------------
    def _say(self, text):
        self.out += (text + "\r\n").encode("cp1252")

    def _format(self, obj, prop):
        typ, value = self.values[(obj, prop)]
        if typ == 10:
            raw = value.encode("cp1252")
            return f"{obj} {prop}:10#0#{{{len(raw)}#{len(raw)}#{value}}}"
        if typ == 8:
            return f"{obj} {prop}:8#0#{value:.3f}#"
        return f"{obj} {prop}:{typ}#0#{int(value)}#"

    def _command(self, line):
        self.sent.append(line)
        argv = tokens(line)
        if not argv:
            return
        cmd = argv[0].upper()
        try:
            if cmd in ("GETVALUE", "GETVALUESTRUCT"):
                key = (int(argv[1]), int(argv[2]))
                if key not in self.values:
                    return self._say("ERROR")
                if cmd == "GETVALUE":
                    typ, value = self.values[key]
                    return self._say(value if typ == 10 else str(value))
                return self._say(self._format(*key))
            if cmd == "SETVALUE":
                key = (int(argv[1]), int(argv[2]))
                if key not in self.values or len(argv) != 4:
                    return self._say("ERROR")
                typ, _ = self.values[key]
                if typ == 10:
                    if self.reject_text:
                        return self._say("ERROR")
                    self.values[key] = (10, argv[3])
                else:
                    self.values[key] = (typ, float(argv[3]))
                return self._say("OK")
            if cmd == "FIRMWARE":
                return self._say("5.1.30 Dec  1 2022")
            if cmd == "READHWVER":
                return self._say("3.6")
            if cmd == "DIR" and argv[1:] == ["A:"]:
                self.out += DIR_S203.encode("cp1252")
                return
            if cmd == "UPLOAD" and argv[1] in self.files:
                self.xm = dict(data=self.files[argv[1]], block=0, state="wait")
                return
        except (IndexError, ValueError):
            pass
        self._say("ERROR")

    def _xmodem(self, data):
        x = self.xm
        for b in data:
            if x["state"] == "wait" and b == ord("C"):
                x["state"] = "send"
                self._block()
            elif x["state"] == "send" and b == 0x06:
                x["block"] += 1
                if x["block"] * 128 >= len(x["data"]):
                    x["state"] = "eot"
                    self.out.append(0x04)
                else:
                    self._block()
            elif x["state"] == "send" and b == 0x15:
                self._block()
            elif x["state"] == "eot" and b == 0x06:
                self.xm = None
                self._say("OK")
        return len(data)

    def _block(self):
        x = self.xm
        part = x["data"][x["block"] * 128:(x["block"] + 1) * 128]
        part = part + b"\x1a" * (128 - len(part))
        n = (x["block"] + 1) & 0xFF
        crc = crc16(part)
        self.out += bytes([0x01, n, 255 - n]) + part + bytes([crc >> 8, crc & 0xFF])
