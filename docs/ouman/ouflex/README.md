# Ouflex

This section collects Ouflex protocol research, point-map constraints and tool findings.

## Research

- [Reverse-engineering findings](research/REVERSE_ENGINEERING.md): bench controller identity, ONC RPC transport, property types, object/menu/application inventory, verified reversible writes, stability findings, Ouflex naming/Modbus evidence, and the 2.3.2 display splash investigation. The report distinguishes bench-verified results from emulation and remaining unknowns.
- [Issue 34 findings](research/ISSUE34.md): the local Ouflex Tool implementation and its evidence boundaries. That report originated on the `feature/issue-34-ouflex-tool` branch; use its linked code/README only when available in that branch.

## Important limits

Ouflex applications are site-specific. Do not treat a point map from one application as universal, scan arbitrary registers, or write unverified properties on a live heating controller. A successful property readback does not guarantee that the display or application runtime has refreshed. The documented splash patch was emulation-only and was not flashed to hardware.

The reverse engineering is substantial at the protocol, property model and captured application-graph levels, but it is not complete firmware disassembly or 100% semantic coverage.
