# Security policy

## Reporting a vulnerability

Please report security problems privately through [GitHub security advisories](https://github.com/artepe/Open-HVAC/security/advisories/new) rather than in a public issue. You should get an answer within a week.

## Scope

Open-HVAC talks to heating controllers on a local network or over USB. Relevant problems include:

- a way to send commands outside a tool's allow-list (for example file, format, boot or firmware commands)
- a write that skips the limit, current-value or readback checks
- a way to make the Ouflex application loader break [its own limits](CONTRIBUTING.md#rules-for-write-paths), for example by writing any other file or by sending without a confirmation or a backup
- leaking credentials, site details or controller backups into logs, exports or the repository.

## Deployment advice

- Keep controllers on an isolated network. Do not expose Modbus TCP, FTP or the Ouflex RPC port to the internet.
- Keep controller exports, backups, logs and credentials outside the repository.

## Before sharing diagnostics

Use **Download diagnostics** from the integration menu. Review the complete report
before attaching it. The Open HVAC and standalone Ouflex integrations provide
counts and status flags. Home Assistant can include other system information.

Keep original logs, saved maps, exports, controller backups and write journals
private. Use a short redacted excerpt or synthetic input for a public issue.
The repository checks catch some common identifiers in tracked text. Review
screenshots, documents and binary files separately.
