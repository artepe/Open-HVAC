"""Integrated display start image for the Ouflex (UI firmware 2.3.2).

Uses the manufacturer's own display update path, reproduced from Ouflex Tool 2.13.6
(DeviceConnectionTool "Update UI" -> CDeviceConnection.UpdateUI -> RPC_Flash) and from the
controller's file server (/root/server -> uploadfile_1_svc -> /bin/updateui):

  1. DEVICE proc 6 runcommand "platform_shutdown.sh"   (the vendor stops the platform first)
  2. operator holds OK + ESC on the display a few seconds -> display bootloader (programming mode)
  3. DEVICE proc 4 uploadfile  op "UI", service code "1324", file = UI binary
     -> controller runs `updateui <file>`, which sends it over /dev/ttyS1 with XModem-CRC
  4. DEVICE proc 6 runcommand "platform.sh"            (restart the platform)

The start image is the only 240 x 64 4-bit BMP in UI 2.3.2 (offset 25164, 7798 bytes).  A
package is accepted only if it is the vendor UI 2.3.2 image with exactly that slot replaced by a
BMP with the same header and palette.  Nothing else in the firmware, the application, I/O or
process parameters is touched.  The display flash cannot be read back over this interface, so the
restore image is the vendor's own UI 2.3.2 binary (SHA-256 below).
"""
import base64
import secrets
import socket
import hashlib
import json
import struct
import time
from datetime import datetime

from outool.rpc import Client, DEVICE, opaque, record, reply, words
import ouman_image

REFERENCE = {  # vendor UI binaries known to this tool: sha256 -> description
    "5facee8919e5545cbdfc84323708fb8a70699a3870c345394afcac94593e9a92": dict(
        version="2.3.2", size=311724, slot=25164, source="Ouflex Tool swversions/Binaries/UI.bin"),
}
BMP_SIZE = 7798
BMP_HEADER = 118  # file header + info header + 16-colour palette
SERVICE_CODE = "1324"  # fixed by Ouflex Tool's RPC_Flash for the UI target; checked by the controller
SCRIPTS = ("platform_shutdown.sh", "platform.sh")
WRITE_TIMEOUT = 330  # vendor: "about 2 minutes"; the call returns after updateui exits


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_bmp(bmp):
    """Return a list of problems; empty means the image fits the start-image slot."""
    problems = []
    if len(bmp) != BMP_SIZE:
        problems.append(f"Size {len(bmp)} bytes, expected {BMP_SIZE}.")
    if len(bmp) < 54:
        return problems + ["Not a BMP file."]
    magic = bmp[:2]
    size, _, _, offset = struct.unpack_from("<IHHI", bmp, 2)
    hs, w, h, planes, bpp, comp = struct.unpack_from("<IiiHHI", bmp, 14)
    if magic != b"BM":
        problems.append("The signature is not BM.")
    if size != len(bmp):
        problems.append("The header size does not match the file.")
    if (offset, hs, w, h, planes, bpp, comp) != (118, 40, 240, 64, 1, 4, 0):
        problems.append(f"Expected 240 × 64, 4 bit, uncompressed, bottom-up (got {w} × {h}, {bpp} bit, compression {comp}).")
    return problems


class DisplayClient(Client):
    """OuTool client limited to the vendor's display-update calls."""

    def runcommand(self, script):
        if script not in SCRIPTS:
            raise ValueError("only the manufacturer's platform scripts are allowed")
        r = self._display_call(6, opaque(script.encode()))
        return r[:4] == words(1)

    def upload_ui(self, data):
        # struct file { string op; filetype {kind 1|2; string name}; string; string; string pwd; bytes data }
        body = (opaque(b"UI") + words(1) + opaque(b"UI") + opaque(b"UI") + opaque(b"UI")
                + opaque(SERVICE_CODE.encode()) + opaque(data))
        r = self._display_call(4, body)
        return struct.unpack("!i", r[:4])[0]

    def _display_call(self, proc, body):
        if proc not in (4, 6):
            raise ValueError("not a display update call")
        if DEVICE not in self.ports:
            self.port(DEVICE)
        xid = secrets.randbits(32)
        tx = words(xid, 0, 2, DEVICE, 1, proc, 0, 0, 0, 0) + body
        deadline = time.monotonic() + self.timeout
        with socket.create_connection((self.host, self.ports[DEVICE]), self.timeout, self.source) as s:
            s.sendall(words(0x80000000 | len(tx)) + tx)
            rx = record(s, deadline)
        return reply(rx, xid)


class OuflexDisplay:
    """Mixin for Ouflex: actions display_* (see module docstring)."""

    def _ddir(self):
        p = self.dir / "display"
        for sub in ("reference", "staged", "backups"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p

    def _reference(self):
        for f in sorted((self._ddir() / "reference").glob("*.bin")):
            data = f.read_bytes()
            ref = REFERENCE.get(sha(data))
            if ref and len(data) == ref["size"]:
                return data, dict(ref, sha256=sha(data), path=str(f))
        raise ValueError("The manufacturer's UI 2.3.2 display software was not found (display/reference).")

    def _djournal(self, entry):
        entry = dict(entry, time=datetime.now().isoformat(timespec="seconds"))
        with open(self._ddir() / "journal.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if self.audit:
            with open(self.audit, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(entry, source="ouflex-display"), ensure_ascii=False) + "\n")

    def _drows(self):
        path = self._ddir() / "journal.jsonl"
        rows = []
        for line in path.read_text("utf-8").splitlines() if path.exists() else ():
            try:
                rows.append(json.loads(line))
            except ValueError:  # a line cut short by a crash
                pass
        return rows

    def _build(self, d):
        """Return (package bytes, report) for mode 'image' (new BMP) or 'restore' (vendor original)."""
        ref, info = self._reference()
        slot = info["slot"]
        original = ref[slot:slot + BMP_SIZE]
        if d.get("mode") == "restore":
            bmp, pkg = original, ref
        else:
            bmp = base64.b64decode(str(d.get("image") or ""), validate=True)
            problems = check_bmp(bmp)
            if problems:
                raise ValueError(" ".join(problems))
            if bmp[:BMP_HEADER] != original[:BMP_HEADER]:
                raise ValueError("The BMP header or palette differs from the original start-up image.")
            pkg = ref[:slot] + bmp + ref[slot + BMP_SIZE:]
        changed = [i for i in range(len(ref)) if ref[i] != pkg[i]]
        report = dict(
            reference=info, slot=slot, image_sha256=sha(bmp), package_sha256=sha(pkg),
            package_size=len(pkg), changed_bytes=len(changed),
            changed_range=[changed[0], changed[-1]] if changed else None,
            only_image_changed=all(slot <= i < slot + BMP_SIZE for i in changed),
            version_marker=b"VER_2.3.2_END" in pkg,
            image_b64=base64.b64encode(bmp).decode(),
            original_b64=base64.b64encode(original).decode(),
        )
        if d.get("package_sha256"):
            report["prepared_package_match"] = d["package_sha256"] == report["package_sha256"]
        return pkg, report

    def do_display_check(self, d):
        """Compatibility check and preview on the Mac only (no device traffic)."""
        _, report = self._build(d)
        return report

    def do_display_prepare(self, d):
        """Back up the restore image and device state, stage the package.  Reads only."""
        pkg, report = self._build(d)
        if not (report["only_image_changed"] and report["version_marker"]):
            raise ValueError("The package would change more than the start-up image.")
        if d.get("package_sha256") and not report["prepared_package_match"]:
            raise ValueError("The selected BIN is not the manufacturer's UI 2.3.2 plus this image.")
        c = self.client(d)
        state = dict(ports=c.discover())
        for path in ("/ftp/deviceversion.txt", "/root/Device/version/swversion.txt", "/ftp/lastupdate.txt"):
            try:
                state[path] = c.download(path).decode("latin1").strip()
            except Exception as e:
                state[path] = f"ERR {e}"
        try:
            state["application"] = c.read(33554538, 77)[1]
        except Exception as e:
            state["application"] = f"ERR {e}"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        bdir = self._ddir() / "backups" / f"{c.host}-{stamp}"
        bdir.mkdir()
        ref, info = self._reference()
        (bdir / "UI-2.3.2-manufacturer.bin").write_bytes(ref)
        (bdir / "startup-image-original.bmp").write_bytes(ref[info["slot"]:info["slot"] + BMP_SIZE])
        (bdir / "manifest.json").write_text(json.dumps(dict(
            host=c.host, device=state, reference=info, staged=report["package_sha256"],
            mode=d.get("mode") or "image",
            note="The display flash cannot be read back. The restore image is the manufacturer's UI 2.3.2 (the same version as on the display)."),
            ensure_ascii=False, indent=2))
        staged = self._ddir() / "staged" / (report["package_sha256"] + ".bin")
        staged.write_bytes(pkg)
        self._djournal(dict(action="prepare", host=c.host, mode=d.get("mode") or "image",
                            package=report["package_sha256"], backup=str(bdir)))
        report.update(device=state, backup=str(bdir))
        return report

    def _staged(self, d):
        h = str(d.get("package_sha256") or "")
        if len(h) != 64 or any(ch not in "0123456789abcdef" for ch in h):
            raise ValueError("Prepare the package first.")
        f = self._ddir() / "staged" / (h + ".bin")
        if not f.exists():
            raise ValueError("The prepared package was not found.")
        data = f.read_bytes()
        if sha(data) != h:
            raise ValueError("The prepared package has changed.")
        return data

    def _confirm(self, d):
        if d.get("authorized") is not True:
            raise ValueError("Confirm the action.")

    def do_display_stop(self, d):
        """Vendor step 1: stop the platform so the display port is free."""
        self._confirm(d)
        self._staged(d)
        c = DisplayClient(self.client(d).host, timeout=60)
        ok = c.runcommand("platform_shutdown.sh")
        self._djournal(dict(action="platform_shutdown", host=c.host, ok=ok))
        return dict(ok=ok)

    def do_display_start(self, d):
        """Vendor step 4 (also the recovery button): start the platform again."""
        c = DisplayClient(self.client(d).host, timeout=120)
        ok = c.runcommand("platform.sh")
        self._djournal(dict(action="platform_start", host=c.host, ok=ok))
        return dict(ok=ok)

    def do_display_write(self, d):
        """Vendor step 3: send the staged package; display must be in programming mode."""
        self._confirm(d)
        if d.get("programming_mode") is not True:
            raise ValueError("Put the display in programming mode (OK + ESC) and confirm.")
        pkg = self._staged(d)
        c = DisplayClient(self.client(d).host, timeout=WRITE_TIMEOUT)
        entry = dict(action="write", host=c.host, package=sha(pkg))
        self._djournal(dict(entry, status=None, started=True))  # in the log also if the connection is lost
        t0, status, error = time.monotonic(), None, None
        try:
            status = c.upload_ui(pkg)
        except Exception as exc:
            error = exc
        entry.update(status=status, seconds=round(time.monotonic() - t0, 1))
        started = False
        try:
            started = DisplayClient(c.host, timeout=120).runcommand("platform.sh")
        except Exception:
            pass
        entry["platform_started"] = started
        if error:
            entry["error"] = str(error) or type(error).__name__
        self._djournal(entry)
        if error:
            raise ValueError(f"The transfer ended without a reply ({entry['error']}), so the image may or may not be "
                             f"on the display. Check the display. Platform restarted: {started}.") from error
        if status != 0:
            raise ValueError(f"The display did not accept the transfer (status {status}). Platform restarted: {started}.")
        return entry

    def do_display_verify(self, d):
        """After restart: platform answers and versions are unchanged; record the operator's visual check."""
        c = self.client(d)
        out = dict(ports=c.discover())
        out["deviceversion"] = c.download("/ftp/deviceversion.txt").decode("latin1").strip()
        out["application"] = c.read(33554538, 77)[1]
        if "seen" in d:
            out["operator_saw_image"] = bool(d["seen"])
            out["package_sha256"] = d.get("package_sha256")
            self._djournal(dict(action="verify", host=c.host, **out))
        return out

    def _written(self, slot):
        """Start image of the package last written to the display with status 0, if staged."""
        last = None
        for e in self._drows():
            if e.get("action") == "write" and e.get("status") == 0 and e.get("package"):
                last = e["package"]
        f = self._ddir() / "staged" / f"{last}.bin" if last else None
        if not f or not f.is_file():
            return None
        data = f.read_bytes()
        if sha(data) != last:
            return None
        return data[slot:slot + BMP_SIZE]

    @staticmethod
    def _png(bmp):
        i, grey = ouman_image.decode(bmp)
        return i, "data:image/png;base64," + base64.b64encode(ouman_image.png(i["width"], i["height"], grey)).decode()

    def do_display_image(self, d):
        """The start image for the editor: the one last written here, else the vendor's."""
        ref, info = self._reference()
        slot = info["slot"]
        vendor = ref[slot:slot + BMP_SIZE]
        current = self._written(slot) or vendor
        i, current_png = self._png(current)
        return dict(width=i["width"], height=i["height"], levels=i["levels"], current=current_png,
                    vendor=self._png(vendor)[1], current_is_vendor=current == vendor)

    def do_display_encode(self, d):
        """Editor pixels (8-bit grey, 240 x 64) -> BMP with the vendor header and palette."""
        ref, info = self._reference()
        slot = info["slot"]
        bmp = ouman_image.encode_like(ref[slot:slot + BMP_SIZE], base64.b64decode(str(d.get("grey") or ""), validate=True))
        problems = check_bmp(bmp)
        if problems:
            raise ValueError(" ".join(problems))
        return dict(image=base64.b64encode(bmp).decode("ascii"), preview=self._png(bmp)[1], bytes=len(bmp))

    def do_display_journal(self, d):
        return dict(rows=self._drows()[-50:])
