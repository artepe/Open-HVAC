"""Receive-only capture for one macOS NIBE EMMY COM device."""
import argparse
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import plistlib
import re
import select
import subprocess
import termios
import time


def devices():
    tree = plistlib.loads(subprocess.check_output(
        ["ioreg", "-a", "-r", "-c", "IOUSBHostDevice", "-l", "-w0"]))

    def ports(node):
        port = node.get("IOCalloutDevice", "")
        if re.fullmatch(r"/dev/cu\.usbmodem[\w.-]+", port):
            yield port
        for child in node.get("IORegistryEntryChildren", []):
            yield from ports(child)

    return sorted({port for node in tree
                   if (node.get("idVendor"), node.get("idProduct")) == (0x03EB, 0x6119)
                   and node.get("USB Product Name") == "NIBE EMMY COM"
                   for port in ports(node)})


def utc():
    return datetime.now(timezone.utc).isoformat()


def capture(port, directory, seconds):
    if subprocess.run(["lsof", "-t", port], capture_output=True, check=False).stdout:
        raise RuntimeError("TTY is already in use")
    fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        # lsof is an advisory check. TIOCEXCL prevents later concurrent opens.
        fcntl.ioctl(fd, termios.TIOCEXCL)
        original = termios.tcgetattr(fd)
        attrs = original.copy()
        # Disable host input translations, flow control, canonical mode and echo.
        attrs[0] = 0
        attrs[3] = 0
        raw_path = directory / "USB_RAW_CAPTURE.bin"
        log_path = directory / "USB_HEX_CAPTURE.log"
        if raw_path.exists() or log_path.exists():
            raise FileExistsError("Use a fresh output directory")
        with raw_path.open("xb") as raw, log_path.open("x", encoding="ascii") as log:
            log.write(f"# Original termios iflag/oflag/cflag/lflag/ispeed/ospeed: {original[:6]}\n")
            if attrs != original:
                termios.tcsetattr(fd, termios.TCSANOW, attrs)
            count = 0
            started = time.monotonic()
            log.write(f"# UTC start {utc()} duration_target_s={seconds}\n")
            log.flush()
            status = "interrupted"
            try:
                while (remaining := started + seconds - time.monotonic()) > 0:
                    if not select.select([fd], [], [], remaining)[0]:
                        break
                    try:
                        data = os.read(fd, 4096)
                    except BlockingIOError:
                        continue
                    if not data:
                        raise OSError("TTY reached EOF")
                    ascii_text = "".join(chr(byte) if 32 <= byte <= 126 else "." for byte in data)
                    raw.write(data)
                    raw.flush()
                    log.write(f"{utc()} +{time.monotonic()-started:.6f}s {count:08x} "
                              f"{data.hex(' ')} |{ascii_text}|\n")
                    log.flush()
                    count += len(data)
                status = "completed"
            finally:
                log.write(f"# UTC end {utc()} elapsed_s={time.monotonic()-started:.6f} "
                          f"bytes={count} status={status}\n")
                if attrs != original:
                    try:
                        termios.tcsetattr(fd, termios.TCSANOW, original)
                    except termios.error as error:
                        log.write(f"# TTY restoration error: {error}\n")
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="directory for a new capture")
    parser.add_argument("--seconds", type=int, default=180, choices=range(1, 3601),
                        metavar="1..3600")
    args = parser.parse_args()
    matches = devices()
    if args.capture is None:
        print(f"NIBE EMMY COM (03eb:6119): {len(matches)} matching TTY(s)")
        return
    if len(matches) != 1:
        parser.error("capture requires exactly one matching TTY")
    args.capture.mkdir(parents=True, exist_ok=True)
    capture(matches[0], args.capture, args.seconds)


if __name__ == "__main__":
    main()
