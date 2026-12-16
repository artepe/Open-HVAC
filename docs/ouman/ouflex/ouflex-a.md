# Ouflex A (second generation)

Ouman ships two different controllers under the Ouflex name, and they do not
share a remote interface. The [EK1 bench notes](README.md) and the
[RPC client](../../../tools/outool/README.md) describe the **legacy Ouflex**
(device 2.3.x, platform 1.8.x). This page describes the newer **Ouflex A**
family (platform 2.1x), which replaced the native ONC RPC interface with an
HTTPS JSON-RPC API. The Modbus slave is common to both, so the Modbus parts of
the Home Assistant integration work on either generation, but the RPC client
does not reach an Ouflex A at all.

The notes here were taken on one Ouflex A running the default ("empty")
application. Values and the exact map depend on the installed application;
check the controller's own map before relying on an address.

## Telling the two generations apart

Ask the Modbus slave for its identity (function 43 / 14, read device
identification). Both answer without a login.

| Object | Legacy Ouflex | Ouflex A |
| --- | --- | --- |
| VendorName (0) | `Ouman` | `Ouman` |
| ProductCode (1) | `Ouflex` | `Ouflex A` |
| Revision (2) | `2.3.x` | `2.1x` (e.g. `2.12.6`) |

A second, quicker signal is the port map. The legacy controller answers the
SunRPC portmapper on TCP/UDP 111 and exposes two RPC services. An Ouflex A
firewalls 111 and answers TCP 22, 443 and 502–505 instead.

## Network services

The firmware allows a small static set of ports and drops the rest
(`iptables` policy `INPUT DROP`; ports 80/8080/50100 are reachable only over
the VPN tunnel, not the LAN):

| Port | Service | Notes |
| --- | --- | --- |
| 22/tcp | SSH (Dropbear) | Service shell. Not part of this project. |
| 443/tcp | HTTPS (civetweb) | React web UI and the JSON-RPC API. |
| 502/tcp | Modbus TCP slave | Internal registers. See below. |
| 503/tcp | Modbus TCP → RTU gateway | Forwards to the internal I/O board bus; see the legacy [research status](research/STATUS-2026-12-14.md) for the back-to-back polling hazard. |
| 504, 505/tcp | Modbus TCP → RTU gateways | The other two serial buses; silent with no slaves attached. |

The web server presents a factory device certificate (`CN=*.ouman.local`), not
a per-site one, so it will not validate against a hostname. `GET /` redirects
to a login page. The only endpoint that answers without a session is the device
name (`GET /deviceinfo/devicename`).

## JSON-RPC API (HTTPS)

The web UI and any integration talk to the controller with JSON-RPC 2.0 over
`POST /api`, after obtaining a session token from `POST /handle_login`
(username and password; the stock roles are admin, service and user). The
request envelope is:

```json
{ "jsonrpc": "2.0", "id": 1, "method": "read", "params": { "objects": [] } }
```

The methods exposed by the device object API are:

| Method | Purpose |
| --- | --- |
| `read`, `write` | Object properties, by object id and property id (the same object/property model as the legacy RPC interface). |
| `readallobjects`, `readobjectsbytype` | Enumerate the application. |
| `readactivealarms`, `readalarmlog` | Alarms, in a chosen format. |
| `savechart`, `getchart`, `getcharts`, `removechart`, `renamechart` | Trend charts. |
| `readmodbus` | Built-in Modbus **master**: poll an external device by type, address, datatype, port, unit id, start register and register count. |

This project does not ship a JSON-RPC client. The point to document is that the
object/property numbers are the same ones the Modbus map and the legacy tools
use, so a map captured on one interface is meaningful on the other.

## Modbus TCP slave (port 502)

The slave serves a flat register map generated from the application. The map
file on the controller (`mbs_tcp.mbs`) has one row per value:

```
<object id>;<datareg>;<regbitmask>;<numberofreg>;<datatype>;<signed>;<property id>;<scaling>;<rw>
```

* `datareg` is the **zero-based** PDU address. A two-register value is 32-bit,
  high word first; the engineering value is `raw / scaling`.
* A read that covers any unmapped register returns exception 2, so read exact
  mapped spans rather than round numbers.
* Unlike the legacy controller, which answers only unit id 9, an Ouflex A
  answered unit ids 1, 9 and 255 with the same map.

The default application groups the map like this:

| Group | Registers | Property | Notes |
| --- | --- | --- | --- |
| System settings | 1–19 | clock 56, time 57, ids | Clock is writable. |
| Physical measures | 200–249 | 85 (present value) | Signed, scaling 10. |
| Measures | 240–274 | 542 | |
| Manual control | 276–315 | 661 | Writable override values. |
| Alarms | 51, 52, 314 | 632, 688, 100000 | 314 is the device alarm bit field. |
| Time programs | 10000–13500 | 85, 661, 604, 543, 588 | Ten schedule objects, 0x120-register blocks. |

The alarm bit field (object 91, property 100000, register 314) uses the same
encoding as the legacy controller — `0x01` active, `0x1c` priority (>>2),
`0x1e0` group (>>5) — and read `0x24` (idle, enabled) on the bench unit, which
matches the legacy [bench notes](README.md).

## What was verified

On one bench Ouflex A, read-only, over Modbus TCP 502:

* device identification `Ouman` / `Ouflex A` / `2.12.6`;
* the physical-measures block decoded with the map above (one input reading a
  real temperature, three reading the open-circuit sentinel −50 °C, the rest
  near zero), consistent with a lightly wired bench unit;
* the alarm bit field reading `0x24`;
* the map extent matching the default application (reads above it return
  exception 2), i.e. the unit was running the empty application.

No login, token, or write was attempted on the HTTPS interface, and no Modbus
write was issued.
