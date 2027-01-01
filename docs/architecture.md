# Architecture

## Overview

NetPulse 0.2 is a single-process, agentless monitoring service.

```text
Browser
  │ HTTP Basic (optional; recommended for any shared access)
  ▼
FastAPI ───────── JSON API / HTML dashboard
  │
  ├── Target validation (Pydantic)
  ├── Probe layer
  │     ├── ICMP: bounded OS ping process
  │     ├── TCP: asyncio connection attempt
  │     ├── HTTP(S): bounded httpx GET
  │     └── DNS: bounded system resolver lookup
  │
  ├── In-process scheduler
  │
  ▼
SQLAlchemy ───── SQLite (targets + check_results + alert_events)
```

## Request and polling flow

1. An authenticated operator registers a target and a check type.
2. Pydantic validates the hostname, URL, port, and polling interval.
3. The scheduler checks enabled targets when their configured interval is due.
4. The probe returns a bounded status, latency, and short message.
5. A check lock serializes probes in one process. No database session is held during the network operation. The latest status, history and any incident event are committed together; older rows are pruned.
6. The dashboard reads summary and target endpoints and refreshes periodically.

## Trust boundaries

- NetPulse does not import, execute, or install software on monitored hosts.
- It does not discover hosts, enumerate subnets, or scan port ranges.
- Target registration is privileged: HTTP monitors cause the NetPulse server to make outbound requests to operator-supplied URLs.
- Probe messages intentionally avoid raw exception text and credentials.
- The health endpoint is a liveness signal only; it does not prove that the database or all monitors are healthy.

## Scaling path

The alpha uses one scheduler in the web process. Do not run multiple Uvicorn workers or multiple replicas with polling enabled: they would schedule duplicate checks. Before horizontal scaling, move polling into a dedicated worker and use a shared database/queue. PostgreSQL, migrations, external alert delivery, role-based access, and SNMP are later design decisions, not implemented features.

## 0.3.0 development architecture

One ASGI process hosts API/UI, a bounded asynchronous coordinator and optional
webhook delivery loop. Striped per-target locks serialize checks, edits and
deletions; a semaphore bounds probe concurrency. Database transactions are not
held open during probes. The topology graph is explicitly registered and acyclic;
the correlation engine reports topmost observed failed ancestors as hypotheses.
Persistent notification jobs deliver with signed, idempotency-friendly requests
and bounded retry attempts. Authentication uses Argon2id passwords and opaque
expiring database-backed sessions/tokens. Additive migrations preserve existing
monitor history; multi-instance job leasing is deferred.
