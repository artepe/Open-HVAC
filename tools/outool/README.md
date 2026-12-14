# Ouflex RPC property client

Experimental Python library for a controller you administer on an isolated network. This is separate from Home Assistant's Modbus integration. No vendor library is needed. **Writes are enabled by default.** Use `Client(host, allow_writes=False)` for a read-only session. Reading a property never initiates a write.

From the project root, import `Client` from `tools.outool`. Supply the controller IPv4 address and the object, property and optional index from your own verified application map.

```python
from tools.outool import Client

def read_setting(host, obj, prop, index=0xffffffff):
    return Client(host, allow_writes=False).read(obj, prop, index)
```

The result is a pair of wire type and value. For a verified setting on your test controller, use `client = Client(host)` and call `client.write(obj, prop, dtype, value, expected=previous, minimum=lower, maximum=upper, index=index)`. Omit the limits for booleans and text.

| Type code | Value |
| --- | --- |
| 1 | Boolean |
| 2, 3, 4 | Unsigned 8, 16, 32-bit integer |
| 5, 6, 7 | Signed 8, 16, 32-bit integer |
| 8, 9 | Float32, float64 |
| 10 | ASCII text subject to controller formatting limits |
| 29 | Unsigned enumeration |

Compound properties and firmware operations are outside this client. The controller determines actual write permissions. This setting does not change Home Assistant access.

Verify the units, allowed range and permission to change that specific setting independently. The caller supplies the limits. Save the original value first. The client checks the type and previous value immediately before writing, skips unchanged values, then verifies a new read against the encoded target. There is a race between the check and the write. A matching read does not prove persistence after restart.

If a timeout, refusal or mismatch occurs, check the device state before any further action. There is no automatic retry or rollback. The tests simulate RPC responses. This version has not been tested against physical hardware.

## Engineering project reader

`tools/outool/project.py` decodes the controller's `/root/tool_data.zip` offline. The archive is
a 7z file holding Ouflex Tool's `device.dev`, a .NET BinaryFormatter project. The reader yields
applications, blocks, wires, I/O, menus and time programs without credentials. It uses only the
standard library and does no network I/O. See
[docs/ouman/ouflex/project](../../docs/ouman/ouflex/project/README.md).
