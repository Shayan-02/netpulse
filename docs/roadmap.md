# NetPulse roadmap

The development preview is intentionally a single-instance, authorized-scope
monitoring application. Do not expose it directly to the public internet.

## Validation gates for a stable release
- Run a long-duration staging load test with 10, 100, and more authorized targets;
  publish hardware, concurrency, interval, latency distribution and memory.
- Exercise IPv4/IPv6 resolution pinning, HTTPS and certificate validation against
  controlled fixtures; verify deployment firewall policy.
- Validate read-only SNMPv3 on a controlled device and webhook retries against
  a receiver; test delivery duplicate handling.
- Verify upgrades from 0.2 backed-up databases and recovery procedures.
- Verify Linux/ARM64 container builds, dependency audit and browser smoke tests.
- Obtain external operator feedback before marking a release stable.

## Next milestones (not shipped)
- OIDC integration (optional TOTP with recovery and revocation is implemented).
- Validate direct Telegram/email adapters against authorized staging services.
- Full metrics-based SNMP, explicit per-device credential provisioning, and
  Prometheus export; no automatic broad network scans.
- Time-weighted availability/SLO reports, pagination and config-as-code.
- PostgreSQL integration and distributed scheduler leases if benchmarks justify them.
- Expand browser smoke tests and perform a full accessibility review.
