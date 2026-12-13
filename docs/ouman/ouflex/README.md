# Ouflex

This section collects Ouflex protocol research, point-map constraints and tool findings.

## Research

- [Reverse-engineering findings](research/REVERSE_ENGINEERING.md): bench controller identity, ONC RPC transport, property types, object/menu/application inventory, verified reversible writes, stability findings, Ouflex naming/Modbus evidence, and the 2.3.2 display splash investigation. The report distinguishes bench-verified results from emulation and remaining unknowns.
- [Issue 34 findings](research/ISSUE34.md): the local Ouflex Tool implementation and its evidence boundaries. That report originated on the `feature/issue-34-ouflex-tool` branch; use its linked code/README only when available in that branch.
- [Follow-up findings and connected test plan](research/FOLLOWUP-2026-12-13.md): corrected inventory counts, property/read coverage, compound-data findings, static library analysis, and a prioritized read-only/reversible test plan for the next connected session.

## Important limits

Ouflex applications are site-specific. Do not treat a point map from one application as universal, scan arbitrary registers, or write unverified properties on a live heating controller. A successful property readback does not guarantee that the display or application runtime has refreshed. The documented splash patch was emulation-only and was not flashed to a physical panel.

The follow-up corrects earlier menu-reference counts and documents additional limits. The reverse engineering remains incomplete at firmware, runtime semantics, object creation/deletion, and cross-application levels.