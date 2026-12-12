# Ouflex OuTool client

Small Python standard-library client for reading Ouflex RPC services. It
discovers services only on the host explicitly supplied by the caller; it does
not scan a network. Keep output files local because device replies may contain
site-specific configuration and live values.

The client defaults to read-only mode. No write-session scripts or captured
device data are included in this public copy. The low-level library contains a
guarded write primitive for protocol research; do not enable it on a live
heating controller.

Example:

```python
from tools.outool import Client

client = Client("192.0.2.10")  # replace with an explicitly authorized host
print(client.discover())
print(client.listdir("/ftp/files"))
print(client.read(100000, 77))
```

Python 3.9+, standard library only. Run from the repository root. RPC is not
authenticated by this client; use an isolated trusted network.
