"""One outstanding FC03 request, using the existing Open-HVAC Modbus codecs."""
from contextlib import contextmanager
import os
import socket
import time

from tools.thermia import modbus


def read_rtu(port, unit, offset, count):
    from tools.service_pro.c203 import c203_rtu

    if port.in_waiting:
        raise OSError("Unexpected RS485 traffic. Use a segment with no other master.")
    request = c203_rtu.request(unit, offset, count)
    if port.write(request) != len(request):
        raise OSError("Incomplete serial transmission")
    port.flush()
    header = port.read(3)
    if len(header) != 3:
        raise TimeoutError("Missing or short RTU header")
    if header[0] != unit or header[1] not in (3, 0x83):
        raise OSError("Unexpected RTU station or function")
    if header[1] == 3 and header[2] != 2 * count:
        raise OSError("Unexpected RTU byte count")
    tail = port.read(2 if header[1] == 0x83 else 2 * count + 2)
    try:
        return c203_rtu.parse(header + tail, unit, count)
    except c203_rtu.DeviceException as exc:
        raise OSError(f"RTU register offset {offset}: {exc}") from exc


@contextmanager
def connection(args):
    """Yield a function of (zero-based offset, word count). No retries or bus discovery."""
    if args.device:
        import serial

        with serial.Serial(args.device, baudrate=args.baud, parity=args.parity,
                           stopbits=args.stop_bits, timeout=1, write_timeout=1,
                           exclusive=True if os.name == "posix" else None) as port:
            if port.read(1):
                raise OSError("Traffic detected. Do not connect a second Modbus master.")

            def read(offset, count):
                time.sleep(0.1)
                return read_rtu(port, args.unit, offset, count)
            yield read
    else:
        with socket.create_connection((args.host, args.port), timeout=3) as sock:
            transaction = 0

            def read(offset, count):
                nonlocal transaction
                time.sleep(0.1)
                transaction = (transaction + 1) & 0xFFFF
                return modbus.read(sock, args.unit, transaction, 3, offset, count)
            yield read
