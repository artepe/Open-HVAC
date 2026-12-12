# Ouflex RPC protocol research (2026-12)

This publication contains the reusable Python client and a summary of protocol
observations from one Ouflex controller running firmware 2.3.3 and platform
1.8.6. It intentionally excludes captured property values, device configuration
files, memory/object dumps, network addresses, and write-session records.

## Findings

- The tested controller exposed ONC RPC (SunRPC) services through its portmapper.
- The tested Modbus TCP probes connected but did not return a Modbus response.
- The client implements RPC record framing, XDR helpers, service discovery,
  property reads, and directory/file reads. It defaults to read-only behavior.
- A separate read-only session on 2026-12-12 confirmed that both RPC services
  answered NULL procedure calls and that a device-file directory could be read.
  It did not repeat the full object/property sweep.
- The prior bench investigation reported reads across 1,444 objects and a
  decoded control/menu graph. Those device-specific captures are not included
  here, so this repository does not independently reproduce or validate every
  reported value.

## Remaining gaps

This is not a 100% reverse engineering of the controller. Object creation and
deletion are untested; complete application firmware disassembly is unfinished;
some uncommon property semantics remain unknown; Modbus behavior and physical
panel comparisons are incomplete. A full production integration, long-term
stability, and behavior on other models or firmware versions are also unverified.

The protocol observations do not establish that arbitrary writes are safe.
Use the client in a trusted, isolated lab and compare any reads with the device
display. The client includes a guarded experimental write primitive, but no write-session script or device-specific write record is included.

## Client

The reusable client source is in [`tools/outool`](../../../../../tools/outool). Its experimental write primitive is disabled by default.
