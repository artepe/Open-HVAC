# Ouflex RPC client

Reads and writes single properties over the Ouflex native RPC interface (ONC RPC, portmapper on port 111). Standard library only. Run from the repository root.

```python
from tools.outool import Client

ro = Client("192.168.1.60", allow_writes=False)
dtype, value = ro.read(obj, prop)          # index defaults to 0xffffffff
```

`read` returns the wire type code and the value. Object and property numbers come from your own controller's application.

| Type code | Value |
| --- | --- |
| 1 | Boolean |
| 2, 3, 4 | Unsigned 8, 16, 32-bit |
| 5, 6, 7 | Signed 8, 16, 32-bit |
| 8, 9 | float32, float64 |
| 10 | ASCII text |
| 29 | Unsigned enum |

## Writing

Writes are enabled by default (`Client(host)`).

```python
client = Client("192.168.1.60")
client.write(obj, prop, dtype, 21.5, expected=21.0, minimum=5, maximum=30)
```

`write` reads the property first and stops if its type or current value doesn't match `expected`. If the value is already the target, nothing is written. After writing it reads the property back and raises if the value differs. You supply `minimum` and `maximum` for numbers; leave them out for booleans and text. It never retries.

The read and the write are separate calls, so another client could change the value in between. A successful readback doesn't prove the value survives a restart.

Compound properties and firmware operations aren't supported. Scalar float writes were tested on the EK1 bench controller and restored by readback; the unit tests use simulated RPC replies.

## Engineering project reader

`tools/outool/project.py` decodes the controller's `/root/tool_data.zip` offline. The archive is
a 7z file holding Ouflex Tool's `device.dev`, a .NET BinaryFormatter project. The reader yields
applications, blocks, wires, I/O, menus and time programs without credentials. It uses only the
standard library and does no network I/O. See
[docs/ouman/ouflex/project](../../docs/ouman/ouflex/project/README.md).
