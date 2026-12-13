import unittest
from unittest.mock import Mock

from tools.outool import Client
from tools.outool.rpc import words, PLATFORM
from tools.outool.parameters import encode


def reply(value):
    return words(1, 1, 8) + encode(8, value) + words(0)


class RpcTests(unittest.TestCase):
    def setUp(self):
        self.client = Client("127.0.0.1", allow_writes=True)
        self.client._call = Mock()

    def change(self, value=2.5):
        return self.client.write(1, 2, 8, value, index=3, expected=1.5,
                                 minimum=1, maximum=3)

    def test_default_read_only(self):
        self.client = Client('127.0.0.1')
        with self.assertRaises(PermissionError):
            self.change()

    def test_explicit_read_only(self):
        for flag in (False, "false"):
            self.client = Client("127.0.0.1", allow_writes=flag)
            with self.assertRaises(PermissionError):
                self.change()

    def test_readback(self):
        self.client._call.side_effect = [reply(1.5), words(0), reply(2.5)]
        self.assertEqual(self.change(), 2.5)
        calls = self.client._call.call_args_list
        self.assertEqual([c.args[1] for c in calls], [4, 5, 4])
        self.assertEqual(calls[1].args, (PLATFORM, 5,
            words(1, 2, 3, 0, 16, 0, 0, 1, 8, 0x40200000, 0)))

    def test_bad_values(self):
        for value in (True, float("nan"), 4):
            with self.assertRaises(ValueError):
                self.change(value)
        self.client._call.assert_not_called()

    def test_stale_or_wrong_type(self):
        for data in (reply(2), words(1, 1, 3, 1, 0)):
            self.client._call.return_value = data
            with self.assertRaises(ValueError):
                self.change()
        self.assertEqual(self.client._call.call_count, 2)

    def test_no_retry(self):
        for responses in ([reply(1.5), words(1)], [reply(1.5), words(0), reply(1.5)]):
            self.client._call = Mock(side_effect=responses)
            with self.assertRaises(RuntimeError):
                self.change()
            self.assertEqual(self.client._call.call_count, len(responses))

    def test_integer_width(self):
        self.assertEqual(encode(4, 65536), words(65536))
        with self.assertRaises(ValueError):
            encode(3, 65536)

    def test_opt_in_write_all_scalars(self):
        for dtype in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 29]:
            with self.subTest(dtype=dtype):
                old, new, bounds = 1, 2, dict(minimum=0, maximum=3)
                if dtype == 1:
                    old, new, bounds = False, True, {}
                elif dtype == 10:
                    old, new, bounds = "old", "new", {}
                elif dtype in (5, 6, 7):
                    old = -1
                def packet(v):
                    return words(1, 1, dtype) + encode(dtype, v) + words(0)
                self.client._call = Mock(side_effect=[packet(old), words(0), packet(new)])
                self.assertEqual(self.client.write(1, 2, dtype, new, expected=old, **bounds), new)

    def test_unsupported(self):
        for dtype, value in [(10, "bad\\x00".replace("\\x00", chr(0))), (30, 2)]:
            with self.assertRaises(ValueError):
                self.client.write(1, 2, dtype, value, expected=value)
        self.client._call.assert_not_called()
