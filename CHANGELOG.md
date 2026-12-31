# Changelog

All notable changes to NetPulse are documented here.

## 0.2.0 - Incident tracking and reliability

- Add persistent outage and recovery events, recent incident API, and dashboard history.
- Suppress duplicate incident events and retain a bounded number of results per target.
- Serialize manual and scheduled checks, release database sessions during network I/O.
- Protect API documentation and require an explicit header for write operations.
- Reject the sample password, enable SQLite foreign keys, and serialize timestamps in UTC.
- Do not follow HTTP redirects or read response bodies; enforce an overall HTTP timeout.
- Add ICMP utility to the container and extend regression tests.

## 0.1.0 - Initial alpha

- Agentless monitoring for ICMP ping, TCP ports, HTTP(S), and DNS.
- FastAPI JSON API and lightweight server-rendered dashboard.
- SQLite persistence for targets and check history.
- Optional HTTP Basic authentication and a loopback-first deployment model.
- Docker Compose example, tests, and GitHub Actions CI.

## 0.3.0 — Development preview

- Bounded concurrent polling and per-target coordination; edit, pause and maintenance scheduling.
- Explicit network CIDR scope with validated-IP pinning; TLS expiry and optional SNMPv3 uptime checks.
- Argon2id user credentials, roles, opaque hashed API tokens and browser sessions, revocation and expiry, login rate limiting and audit trail.
- Explicit dependency DAG and possible root-cause correlation; measured availability and latency statistics.
- Additive database migration and persistent signed webhook delivery retries.
- Dashboard search, filters, editing, latency chart and correlation panel; container release workflow.


### Additional preview hardening

- Encrypted optional TOTP, atomic replay prevention, one-time hashed recovery codes,
  credential revocation on enrollment/disable, and browser security controls.
- Native Telegram and TLS/STARTTLS SMTP delivery with independent persistent retries.
- Redacted authentication validation responses and browser sign-in redirect.
- Browser smoke CI and additional regression tests.

### Launch-readiness preview

- Isolated read-only dashboard demo using synthetic data, with browser regression checks.
- Reproducible SQLite scheduler benchmark, refreshed README and operator documentation.
- Distribution build verification, release gates, dependency update configuration and screenshot artifacts.
