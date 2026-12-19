"""Serial client with a minimum gap between requests. Reads only."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from os.path import realpath
from time import monotonic, sleep

import serial
from serial.tools.list_ports import comports

from .profile import PROFILES, identity, profile_values, sensor_faults
from .protocol import ACK, ProtocolError, Rejected, read_request, read_response, write_ack, write_request

BAUD = 4800
FTDI = (0x0403, 0x6001)
RESPONSE_TIMEOUT = 1.5
MIN_GAP = 0.18
SCAN_GAP = 0.5
IO_ERRORS = (OSError, ProtocolError)


class ScanInterrupted(Exception):
    """The sweep stopped and has partial evidence."""
    def __init__(self, message, records):
        super().__init__(message)
        self.records = records


def port_candidates():
    return [port for port in comports() if (port.vid, port.pid) == FTDI]


def resolve_port(requested=None, adapter_serial=None):
    if requested and requested != "auto":
        return requested
    candidates = port_candidates()
    if adapter_serial:
        candidates = [port for port in candidates if port.serial_number == adapter_serial]
    if len(candidates) != 1:
        raise OSError(f"Found {len(candidates)} matching FTDI serial ports. Select the local port.")
    return candidates[0].device


def usb_serial(path):
    match = next((p for p in comports() if realpath(p.device) == realpath(path)), None)
    return match.serial_number if match else None


class Client:
    def __init__(self, port=None, *, trace=None, timeout=RESPONSE_TIMEOUT, gap=MIN_GAP,
                 strict=False, response_decoder=None):
        self.requested_port = port
        self.strict = strict
        self.response_decoder = response_decoder
        self.trace = trace
        self.timeout = timeout
        self.gap = max(MIN_GAP, gap)
        self.port = None
        self.device = None
        self.profile = None
        self.adapter_serial = None
        self.stats = Counter({key: 0 for key in (
            "opens", "io_errors", "tx_frames", "rx_frames", "tx_bytes", "rx_bytes",
            "timeouts", "invalid", "rejected", "accepted", "alternate_status", "unexpected_rx_bytes")})
        self.last_response_ms = None
        self.last_status = None
        self.last_error = None

    def _emit(self, direction, data, address=None):
        if self.trace is not None:
            self.trace(datetime.now(timezone.utc).isoformat(), direction, data, address)

    def open(self):
        if self.port is None:
            path = resolve_port(self.requested_port, self.adapter_serial)
            self.port = serial.Serial(path, BAUD, bytesize=8, parity="N", stopbits=1,
                                      timeout=0, write_timeout=1, xonxoff=False,
                                      rtscts=False, dsrdtr=False, exclusive=True)
            self.stats["opens"] += 1
            self.adapter_serial = usb_serial(path)
            self._next_request = monotonic() + 0.5
        return self.port

    def close(self):
        if self.port is not None:
            port, self.port = self.port, None
            port.close()

    def __enter__(self):
        # Open through the first operation so it is covered by its error handling.
        return self

    def __exit__(self, *_):
        self.close()

    def _read_available(self, port, address=None):
        # With a positive timeout Darwin's readiness notification can yield no
        # bytes on an idle FTDI. Polling a nonblocking fd avoids this ambiguity.
        data = port.read(min(port.in_waiting, 4096))
        if data:
            self.stats["rx_bytes"] += len(data)
            self._emit("RX", data, address)
        return data

    def passive(self, duration=10):
        port = self.open()
        deadline = monotonic() + duration
        count = 0
        while monotonic() < deadline:
            count += len(self._read_available(port))
            sleep(0.01)
        return count

    def _exchange(self, address, request, decoder=None):
        port = self.open()
        sleep(max(0, self._next_request - monotonic()))
        pending = self._read_available(port)
        self.stats["unexpected_rx_bytes"] += len(pending)
        if self.strict and pending:
            raise ProtocolError("Unexpected traffic before a read")
        sent = port.write(request)
        self.stats["tx_bytes"] += sent
        self._emit("TX", request[:sent], address)
        if sent != len(request):
            raise OSError("Incomplete serial transmission")
        self.stats["tx_frames"] += 1
        start = monotonic()
        buffer = bytearray()
        error = None
        while monotonic() < start + self.timeout:
            buffer.extend(self._read_available(port, address))
            while buffer:
                if buffer[0] != 2:
                    if self.strict:
                        raise ProtocolError(f"Expected STX, received 0x{buffer[0]:02X}")
                    index = buffer.find(b"\x02")
                    discard = index if index > 0 else len(buffer)
                    self.stats["unexpected_rx_bytes"] += discard
                    del buffer[:discard]
                    continue
                if len(buffer) < 3 or len(buffer) < buffer[2] + 4:
                    break
                size = buffer[2] + 4
                frame = bytes(buffer[:size])
                del buffer[:size]
                if self.strict and buffer:
                    raise ProtocolError("Trailing serial data")
                if frame == request:  # Local half-duplex echo if present.
                    if self.strict:
                        raise ProtocolError("Unexpected request echo")
                    self.stats["unexpected_rx_bytes"] += size
                    continue
                self.stats["rx_frames"] += 1
                try:
                    if decoder is not None:
                        payload = decoder(frame, address)
                    elif self.response_decoder is None:
                        # EH-201/V firmware 1.28 also returned status 02.
                        payload = read_response(frame, address, alternate_status=0x02)
                    else:
                        payload = self.response_decoder(frame, address)
                except Rejected:
                    self.last_response_ms = round((monotonic() - start) * 1000, 1)
                    raise
                except ProtocolError as exc:
                    if self.strict:
                        raise
                    error = exc
                else:
                    self.last_status = frame[1]
                    if decoder is None and frame[1] != ACK:
                        self.stats["alternate_status"] += 1
                    self.last_response_ms = round((monotonic() - start) * 1000, 1)
                    return payload
            sleep(0.005)
        if error is not None:
            raise error
        if buffer:
            raise ProtocolError("Incomplete serial response")
        raise TimeoutError(f"No response for ID {address}")

    def read(self, address):
        request = read_request(address)
        try:
            result = self._exchange(address, request)
        except Rejected:
            self.stats["rejected"] += 1
            raise
        except ProtocolError as error:
            self.stats["invalid"] += 1
            self.last_error = str(error)
            raise
        except TimeoutError as error:
            self.stats["timeouts"] += 1
            self.last_error = str(error)
            raise
        except OSError as error:
            self.stats["io_errors"] += 1
            self.last_error = type(error).__name__
            self.close()
            raise
        else:
            self.stats["accepted"] += 1
            return result
        finally:
            self._next_request = monotonic() + self.gap

    def write(self, address, payload):
        """Send one whole-block write once. Never retried: on any error the caller reads back."""
        request = write_request(address, payload)
        try:
            self._exchange(address, request, decoder=write_ack)
        except ProtocolError as error:
            self.stats["invalid"] += 1
            self.last_error = str(error)
            raise
        except TimeoutError as error:
            self.stats["timeouts"] += 1
            self.last_error = str(error)
            raise
        except OSError as error:
            self.stats["io_errors"] += 1
            self.last_error = type(error).__name__
            self.close()
            raise
        else:
            self.stats["writes"] += 1
        finally:
            self._next_request = monotonic() + self.gap

    def identify(self):
        if self.port is not None and self.device is not None:
            return self.device
        payload = self.read(1)
        device = identity(payload)
        if self.device is not None and self.device != device:
            self.close()
            raise ProtocolError("Controller identity changed after reconnect")
        self.device = device
        self.profile = PROFILES[device.wire_model]
        return device

    def snapshot(self):
        try:
            return self._snapshot()
        except IO_ERRORS as error:
            self.last_error = str(error) if isinstance(error, ProtocolError) else type(error).__name__
            self.close()
            raise

    def _snapshot(self):
        self.identify()
        # The primary reading also acts as a liveness check even when its
        # current payload is a valid frame carrying a sensor fault.
        reference = self.profile.reference_id
        blocks = {reference: self.read(reference)}
        errors = {}
        for address in self.profile.addresses:
            if address != reference:
                try:
                    blocks[address] = self.read(address)
                except (ProtocolError, TimeoutError) as error:
                    errors[address] = str(error)
        points = profile_values(self.profile, blocks)
        return {"device": self.device.public(), "points": points, "errors": errors,
                "sensor_faults": sensor_faults(self.profile, points)}

    def sweep(self, start=0, end=255):
        if not 0 <= start <= end <= 255:
            raise ValueError("Expected 0 <= start <= end <= 255")
        records = []
        previous_gap, self.gap = self.gap, max(self.gap, SCAN_GAP)
        consecutive = 0
        try:
            self.identify()
            reference = self.profile.reference_id
            for address in range(start, end + 1):
                if (address - start) % 16 == 0:
                    self.read(reference)
                try:
                    payload = self.read(address)
                    record = {"id": address, "status": "accepted", "payload": payload.hex(),
                              "response_status": self.last_status}
                except Rejected:
                    record = {"id": address, "status": "rejected"}
                except (ProtocolError, TimeoutError) as error:
                    record = {"id": address, "status": "error", "error": str(error)}
                records.append(record)
                consecutive = consecutive + 1 if record["status"] == "error" else 0
                if consecutive >= 3:
                    raise ProtocolError("Three consecutive scan errors")
            self.read(reference)
        except (OSError, ProtocolError, KeyboardInterrupt) as error:
            raise ScanInterrupted(str(error) or "Interrupted by operator", records) from error
        finally:
            self.gap = previous_gap
        return records

    def backup(self):
        device = self.identify()
        blocks = {}
        errors = {}
        for address in self.profile.settings_ids:
            try:
                blocks[str(address)] = self.read(address).hex(" ").upper()
            except (TimeoutError, ProtocolError) as error:
                errors[str(address)] = str(error)
        return {"device": device.public(), "time_utc": datetime.now(timezone.utc).isoformat(),
                "settings_blocks": blocks, "errors": errors, "restorable": False,
                "coverage": "Observed settings block IDs only"}

    def diagnostics(self):
        return {"serial": {"baud": BAUD, "data_bits": 8, "parity": "N", "stop_bits": 1,
                           "flow_control": "none"},
                "stats": dict(self.stats), "last_response_ms": self.last_response_ms,
                "last_accepted_status": self.last_status,
                "last_error": self.last_error}
