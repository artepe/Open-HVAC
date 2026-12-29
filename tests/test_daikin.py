"""Offline R454C recorder tests. No physical device or network access required."""
import csv
from io import BytesIO, StringIO
import struct
from unittest.mock import patch

import pytest

from tools.daikin.__main__ import demo, main, record
from tools.daikin.profile import BLOCKS, active_alarms, readings, scan
from tools.daikin.transport import read_rtu
from tools.service_pro.c203.c203_rtu import crc


def data():
    return next(demo())[2]


def test_both_circuits_and_unknown_bits():
    words = data()
    words.update({299: 1 << 11, 296: 1 << 6, 398: 256, 498: 256,
                  399: 1024, 499: 1024, 397: 384, 497: 256, 496: 4})
    assert active_alarms(words) == {
        "Unit Water flow loss [299.11]", "Unit Unknown [296.6]",
        "C1 Low pressure ratio [398.8]", "C2 Low pressure ratio [498.8]",
        "C1 Fan fault [399.10]", "C2 Fan fault [499.10]",
        "C1 Compressor drive link [397.7]", "C1 Compressor drive fault [397.8]",
        "C2 Compressor drive fault [497.8]", "C2 Fan drive link [496.2]",
    }


def test_annex_a_word_example_and_high_bit():
    words = data()
    words.update({498: 1089, 298: 0x8000})
    assert active_alarms(words) == {
        "C2 Motor overtemperature [498.0]", "C2 Low discharge superheat [498.6]",
        "C2 High pressure switch [498.10]", "Unit Water outlet reset [298.15]",
    }


def test_first_sample_is_a_baseline_and_changes_are_not_repeated():
    output = StringIO()
    active = {**data(), 397: 256}
    record([("a", "b", active), ("c", "d", active), ("e", "f", data())], output, "test")
    first, same, last = csv.DictReader(StringIO(output.getvalue()))
    assert first["baseline"] == "1" and first["active"] == "C1 Compressor drive fault [397.8]"
    assert not first["appeared"] and not same["appeared"] and not same["cleared"]
    assert last["cleared"] == first["active"] and not last["active"]
    assert (first["outdoor_C"], first["c1_capacity_pct"], first["c2_rla_pct"]) == ("-3.8", "54.0", "52.0")
    assert first["raw_397"] == "256" and last["raw_397"] == "0"


def test_demo_offline_no_overwrite(tmp_path):
    path = tmp_path / "demo.csv"
    with patch("tools.daikin.__main__.connection", side_effect=AssertionError):
        assert main(["--demo", "--csv", str(path)]) == 0
        content = path.read_text()
        assert main(["--demo", "--csv", str(path)]) == 1
        assert path.read_text() == content
    rows = list(csv.DictReader(StringIO(content)))
    assert len(rows) == 5 and all(row["source"] == "demo" for row in rows)
    assert rows[2]["appeared"].count("Low pressure ratio") == 2
    assert rows[3]["cleared"] == rows[2]["appeared"]
    assert rows[4]["pump_request"] == "1" and "Water flow loss" in rows[4]["active"]


@pytest.mark.parametrize("base", [0, 1])
def test_printed_addresses_and_pump_option(base):
    words = {**data(), 201: 7}

    def read(offset, count):
        return [words[i + base] for i in range(offset, offset + count)]

    assert scan(read, base, pump=True) == data()
    assert "pump_pct" not in readings(scan(read, base))
    assert readings(scan(read, base, pump=True))["unit_dp_kPa"] == 39


def test_wrong_family_and_incomplete_read_stop_before_decoding():
    with pytest.raises(ValueError, match="POL468"):
        scan(lambda offset, count: [6])
    with pytest.raises(ValueError, match="296"):
        scan(lambda offset, count: [7] if offset == 200 else [0] * (count - 1))


class FakeTCP:
    """Check every MBAP header and read offset. Fail during the second scan."""
    def __init__(self):
        self.requests = []
        self.words = {**data(), 201: 7, 398: 256}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def sendall(self, packet):
        tid, protocol, length, unit, fc, offset, count = struct.unpack(">HHHBBHH", packet)
        assert (tid, protocol, length, unit, fc) == (len(self.requests) + 1, 0, 6, 8, 3)
        self.requests.append((offset, count))
        if self.requests.count((395, 4)) == 2:
            raise TimeoutError("Lost drive")
        values = [self.words[offset + 1 + i] for i in range(count)]
        self.reply = BytesIO(struct.pack(f">HHHBBB{count}H", tid, 0, count * 2 + 3, 8, 3, count * 2, *values))

    def recv(self, size):
        return self.reply.read(min(size, 3))


def test_tcp_interrupted_scan_does_not_clear_alarms(tmp_path, capsys):
    tcp = FakeTCP()
    path = tmp_path / "test.csv"
    with patch("socket.create_connection", return_value=tcp), patch("time.sleep"):
        assert main(["--host", "test", "--unit", "8", "--count", "2", "--csv", str(path)]) == 1
    assert tcp.requests[:len(BLOCKS) + 1] == [(200, 1)] + [(n - 1, k) for n, k in BLOCKS]
    assert "Lost drive" in capsys.readouterr().err
    row, = csv.DictReader(StringIO(path.read_text()))
    assert row["active"] == "C1 Low pressure ratio [398.8]" and not row["cleared"]


class Port:
    in_waiting = 0

    def __init__(self, reply):
        self.read = BytesIO(reply).read
        self.sent = []

    def write(self, packet):
        self.sent.append(packet)
        return len(packet)

    def flush(self):
        pass


def test_rtu_read_crc_exception_and_bus_traffic():
    port = Port(bytes.fromhex("010302000a3843"))
    assert read_rtu(port, 1, 0, 1) == [10]
    assert port.sent == [bytes.fromhex("010300000001840a")]
    with pytest.raises(OSError, match="CRC"):
        read_rtu(Port(bytes.fromhex("010302000a3842")), 1, 0, 1)
    with pytest.raises(OSError, match="station"):
        read_rtu(Port(bytes.fromhex("020302000a3843")), 1, 0, 1)
    with pytest.raises(TimeoutError):
        read_rtu(Port(bytes.fromhex("0103")), 1, 0, 1)
    error = bytes.fromhex("018302")
    with pytest.raises(OSError, match="0x02"):
        read_rtu(Port(error + crc(error).to_bytes(2, "little")), 1, 0, 1)
    port.in_waiting = 1
    with pytest.raises(OSError, match="traffic"):
        read_rtu(port, 1, 0, 1)
    assert len(port.sent) == 1


@pytest.mark.parametrize("args", [["--host", "test"], ["--host", "test", "--unit", "0"],
                                  ["--device", "/dev/fake", "--unit", "1"],
                                  ["--host", "test", "--unit", "1", "--count", "-1"]])
def test_invalid_arguments_never_open_a_connection(args):
    with patch("tools.daikin.__main__.connection", side_effect=AssertionError):
        with pytest.raises(SystemExit) as exc:
            main(args)
    assert exc.value.code == 2
