<p align="center">
  <img src="docs/assets/brand.svg" alt="NetPulse — network and service availability at a glance" width="850">
</p>

# NetPulse

[![CI](https://github.com/Shayan-02/netpulse/actions/workflows/ci.yml/badge.svg)](https://github.com/Shayan-02/netpulse/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-3edcc0)](LICENSE)
[![Status](https://img.shields.io/badge/status-alpha-orange)](CHANGELOG.md)

**A lightweight, self-hosted dashboard for monitoring your authorized network and services.**
Register a target, track uptime and latency, and inspect declared upstream dependencies
when an outage occurs. No agents, broad network discovery, or external monitoring platform required.

[Try without installing](#try-without-installing) · [Quick start](#quick-start) · [Distribution](#distribution-and-verification) · [FAQ](#faq) · [Features](#features) · [Documentation](#documentation)

## Try without installing

**[Download the standalone HTML demo](docs/demo/index.html)** using GitHub’s download
button, then open the saved file in your browser. No server, Python, sign-up or
network access required. Search eight synthetic monitors, filter by group/status,
inspect latency samples and see a possible upstream cause. It never contacts any
address or stores data. This offline preview is static-hosting-ready but not yet
published to GitHub Pages.

### Explore the actual dashboard locally

Try the running NetPulse application without configuring a network, database or
credentials. While reviewing PR #3, check out its preview branch after cloning;
once merged, the default branch will include this version.

```bash
git clone https://github.com/Shayan-02/netpulse.git
cd netpulse
# When reviewing the unmerged preview:
# git switch flagship/netpulse-0.3-preview
python -m pip install .
netpulse-demo
```

Open <http://127.0.0.1:8080>. Explore eight synthetic targets, latency history,
status filters, incident events and possible upstream causes. The demo is
loopback-only, read-only and memory-backed. It ignores real deployment settings
and never runs probes or notifications.

![Real demo dashboard captured in Chromium; eight synthetic targets](docs/assets/netpulse-dashboard.png)

[View the latency history and incident detail screenshot](docs/assets/netpulse-history.png).

## Quick start

From a checked-out copy of the reviewed source, use Docker Compose or Python 3.11+.
ICMP additionally needs the operating
system's `ping` executable. **Install from this repository, not `pip install netpulse`;
[that public PyPI name](https://pypi.org/project/netpulse/) belongs to another project.**

```bash
cp .env.example .env
# Set a unique NETPULSE_PASSWORD and explicitly authorized NETPULSE_ALLOWED_CIDRS.
# Use NETPULSE_COOKIE_SECURE=false only for HTTP on loopback.
docker compose up --build -d
```

Then open <http://127.0.0.1:8080/login>. For Python-only setup and upgrades,
see the [operator guide](docs/guide.md). Use one application instance, keep it
private, and use an HTTPS reverse proxy for authorized remote access.

## Distribution and verification

| Path | Who it is for | Status |
| --- | --- | --- |
| [Standalone HTML](docs/demo/index.html) | First look, no install | Synthetic preview, downloadable |
| Source / Docker Compose build | Operators validating authorized targets | Alpha preview, build from reviewed source |
| GHCR Linux amd64 / arm64 image | Operators using a verified release | Prepared; not published by this PR |

Do **not** install the unrelated PyPI package named `netpulse`. After a maintainer
publishes a GitHub release, follow its exact tag and GHCR digest instructions.
Verify the multi-architecture digest with `docker buildx imagetools inspect` and
pin the reported `ghcr.io/shayan-02/netpulse@sha256:…` reference instead of a
mutable tag. Do not copy a digest from an unverified source. See the
[release checklist](docs/releasing.md) for audit limitations and validation steps.

## Features

| Monitor | Understand | Operate |
| --- | --- | --- |
| ICMP, TCP, HTTP(S), DNS | Live status, history and latency samples | Admin / operator / viewer |
| TLS expiry, optional SNMPv3 uptime | Outage/recovery events and explicit dependency graph | Argon2id, optional TOTP and expiring API tokens |
| Bounded concurrent scheduling and CIDR scope | Search, filtering, sample availability and p95 latency | Maintenance, webhook, Telegram and TLS SMTP |

Dependency correlation identifies **possible** common causes from registered
upstreams; it does not prove root cause. Availability statistics are
sample-based, not a contractual time-weighted SLA.

## Benchmarks

500 synthetic targets, file-backed SQLite, simulated 20 ms probes:
median cycle time was **1.75 s** with concurrency 10 versus **11.71 s** with
concurrency 1 (three trials per scenario). Each target's result was persisted.
This is a scheduler benchmark, not a real-world capacity guarantee.

[Reproduce the benchmark and review raw measurements](docs/benchmarks.md).

## FAQ

**Does the browser preview perform real monitoring?** No. Downloaded HTML is a
fixed synthetic snapshot; the local Python demo is the real UI with isolated
in-memory synthetic data. Neither sends probes or notifications.

**Why is my monitor unknown or down?** Check the configured protocol, authorized
CIDR, DNS, timeout and ICMP tool availability. See the [operator guide](docs/guide.md).
A downstream status may be explained by an upstream outage, but verify the cause.

**Can I expose the dashboard publicly?** Do not expose it directly. Use a private
network and a reviewed HTTPS reverse proxy, strong authentication and explicit
monitoring scope. Review [security guidance](SECURITY.md) before deployment.

**How can I suggest a feature or report a bug?** [Open an issue](https://github.com/Shayan-02/netpulse/issues)
with your use case, expected behavior, sanitized logs, and version or commit.
Security reports should follow the [security policy](SECURITY.md); avoid public
credentials or target addresses.

## Documentation

- [Installation, configuration and API](docs/guide.md)
- [Account security, MFA and notifications](docs/account-security.md)
- [Architecture](docs/architecture.md) · [Roadmap](docs/roadmap.md)
- [Benchmark method and data](docs/benchmarks.md)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Release checklist](docs/releasing.md) · [Launch checklist](docs/launch.md)

## Status and scope

NetPulse is an alpha for explicitly authorized monitoring, not a complete NMS,
port scanner, security audit or high-availability scheduler. Multi-instance
scheduling, comprehensive SNMP metrics and independent security assessment are
future work. Real integrations and scale must be validated in staging.

MIT · Maintained by Shayan Shahbazi.
