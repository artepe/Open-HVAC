"""Modbus TCP frames. read() can only send the read functions."""
import struct


class ModbusError(Exception):
    """The pump answered with a Modbus exception code."""


def read_exact(sock, count):
    data = b""
    while len(data) < count:
        part = sock.recv(count - len(data))
        if not part:
            raise ConnectionError("The other end closed the connection")
        data += part
    return data


def exchange(sock, unit, transaction, request):
    """Send one request and return the answer, both without the Modbus TCP header."""
    sock.sendall(struct.pack(">HHHB", transaction, 0, len(request) + 1, unit) + request)
    reply, protocol, length, sender = struct.unpack(">HHHB", read_exact(sock, 7))
    if (reply, protocol, sender) != (transaction, 0, unit) or not 3 <= length <= 254:
        raise ConnectionError("Invalid Modbus header")
    answer = read_exact(sock, length - 1)
    if answer[0] == request[0] | 128 and len(answer) == 2:
        raise ModbusError(f"exception {answer[1]}")
    if answer[0] != request[0]:
        raise ConnectionError("Invalid Modbus response")
    return answer


def read(sock, unit, transaction, fc, address, count=1):
    """Return `count` bits (FC01, FC02) or 16-bit words (FC03, FC04)."""
    if fc not in (1, 2, 3, 4) or not 1 <= count <= 16 or not 0 <= address <= 65536 - count:
        raise ValueError("Only FC01-FC04 reads of 1-16 values are allowed")
    answer = exchange(sock, unit, transaction, struct.pack(">BHH", fc, address, count))
    size = (count + 7) // 8 if fc <= 2 else 2 * count
    if (answer[1], len(answer)) != (size, size + 2):
        raise ConnectionError("Invalid Modbus response")
    if fc <= 2:
        return [answer[2 + i // 8] >> i % 8 & 1 for i in range(count)]
    return list(struct.unpack(f">{count}H", answer[2:]))
