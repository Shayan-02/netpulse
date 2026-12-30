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
