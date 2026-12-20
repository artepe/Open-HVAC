"""Read-only Studio contract tests. Only ever connect to our in-process loopback fixture."""
import base64
import struct
import threading
import unittest
from unittest.mock import patch

from tools.ouflex_simulator import Server
from tools.service_pro.studio import connections, dispatch, poll


def point(name="temperature", function=3, address=2, fmt="i16", scale=10):
    return dict(id=name, function=function, address=address, format=fmt, divisor=scale)


class StudioTests(unittest.TestCase):
    def test_connections_preserve_rows(self):
        csv = (b"\xef\xbb\xbfapp,period,block,port,type,object,property,index,name\n"
               b'Heat,200,Sensor,Out,1,100,85,0,"AI,1"\n'
               b"Heat,200,PID,In,0,100,85,0,\nHeat,200,PID,NC,0,0,0,0,\n")
        rows = dispatch(dict(operation="connections", data=base64.b64encode(csv)))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["name"], "AI,1")
        self.assertEqual(rows[1]["name"], "")
        self.assertEqual(rows[2]["object"], 0)

    def test_reject_malformed(self):
        for body in [b"hi", b"a,b,c,d,e,f,g,h,i\n",
                     b"a,b,c,d,e,f,g,h,i\nHeat,1,x,p,1,-1,1,0,\n",
                     b"a,b,c,d,e,f,g,h,i\nHeat,1,x,p,1,4294967296,1,0,\n"]:
            with self.assertRaises(ValueError):
                connections(body)
        with self.assertRaises(ValueError):
            dispatch({"operation": "write"})

    def test_ek1_slots(self):
        data = bytearray(272)
        struct.pack_into("<I", data, 8, 38600714)
        data[25:28] = b"abc"
        self.assertEqual(dispatch(dict(operation="messages", data=base64.b64encode(data))),
                         [dict(slot=0, object_id=38600714, text="abc")])

    def test_reject_before_network(self):
        with patch("socket.create_connection") as connect:
            for bad in [point(function=f) for f in (True, 0, 5, 6, 15, 16, 43)] + [
                    point(address=65536), point(address=-1), point(scale=0), point(fmt="rpc"),
                    point(function=2), point(fmt="ek1"), point(scale=float("nan"))]:
                bad["id"] = "bad"
                with self.assertRaises(ValueError):
                    poll(dict(host="127.0.0.1", port=502, unit=1, points=[point(), bad]))
            connect.assert_not_called()

    def test_loopback_reads_only(self):
        with Server(("127.0.0.1", 0)) as server:
            server.model.holding[4] = 0x2d
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                request = dict(host="127.0.0.1", port=server.server_address[1], unit=1,
                               points=[point(), point("same", 3, 2, "u16", 1),
                                       point("alarm", 3, 4, "ek1", 1), point("coil", 1, 0, "u16", 1),
                                       point("input", 2, 0, "u16", 1), point("ai", 4, 0, "u16", 1),
                                       point("missing", 3, 77)])
                response = poll(request)
                values = response["values"]
                self.assertEqual(values["temperature"]["value"], -12.3)
                self.assertEqual(values["same"]["value"], 0xff85)
                self.assertEqual(values["alarm"], dict(value=1, priority=3, group=1))
                self.assertEqual(values["input"]["value"], 1)
                self.assertEqual(values["coil"]["value"], 0)
                self.assertEqual(values["ai"]["value"], 23)
                self.assertEqual(set(response["failures"]), {"missing"})
                self.assertNotIn("missing", values)
                self.assertEqual([p[0] for p in server.model.requests], [3, 3, 1, 2, 4, 3])
                server.model.bad_transaction = True
                request["points"] = [point()]
                self.assertIn("temperature", poll(request)["failures"])
            finally:
                server.shutdown()
                thread.join()
