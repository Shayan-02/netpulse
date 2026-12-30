# NetPulse

**A lightweight, agentless network and service monitoring dashboard.**

NetPulse is an early alpha for operators who need a small, self-hostable view of the availability of servers and services they are authorized to monitor. It checks explicitly registered targets; it does not perform network discovery or broad port scans.

![CI](https://github.com/Shayan-02/netpulse/actions/workflows/ci.yml/badge.svg)

## What is included in 0.2.0

- **Ping:** one bounded ICMP echo attempt using the operating system's `ping` utility.
- **TCP:** connection checks for a specified host and port.
- **HTTP(S):** GET checks with a bounded timeout; reads status/headers only and does not follow redirects.
- **DNS:** hostname resolution checks.
- **Dashboard:** current state, latency, manual checks, per-target history, and recent incident events.
- **History:** timestamped results stored in SQLite with a configurable per-target retention limit.
- **Incident log:** an outage event on the first failure, and recovery when the target responds again; repeated failures and unknown results do not duplicate events.
- **API:** JSON endpoints for targets, summaries, manual checks, and history.
- **Scheduler:** background polling with per-target intervals.
- **Authentication:** optional HTTP Basic authentication, enabled in the Docker Compose example.

This release is an availability monitor, not a complete NMS, security scanner, or replacement for dedicated SNMP/metrics platforms. SNMP, alert delivery, multi-user roles, and long-term metrics are planned only after the MVP is validated.

## Requirements

- Python 3.11 or newer.
- A `ping` executable for ICMP checks (TCP, HTTP, and DNS checks do not need it).
- Permission to connect to the target systems and services.

## Run locally

```bash
git clone https://github.com/Shayan-02/netpulse.git
cd netpulse
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
```

Edit `.env` and set a unique, long `NETPULSE_PASSWORD`. Then start the app:

```bash
uvicorn netpulse.main:app --host 127.0.0.1 --port 8080
```

Open <http://127.0.0.1:8080>. The browser will request the configured HTTP Basic credentials. The API docs are available at `/docs` after authentication.

For a local-only development session, authentication can be disabled with `NETPULSE_AUTH_ENABLED=false`; do not use that setting when binding to a network interface.

## Run with Docker Compose

```bash
cp .env.example .env
# Edit .env and replace NETPULSE_PASSWORD with a long random value.
docker compose up --build -d
```

The Compose file publishes the dashboard on `127.0.0.1:8080` only. Put a properly configured TLS reverse proxy in front of it if remote access is required. Do not expose the container port directly to the public internet.

## Add a monitor

From the dashboard, choose a check type and enter a target:

| Type | Target example | Port |
| --- | --- | --- |
| Ping | `192.168.1.1` or `router.local` | Not used |
| TCP | `192.168.1.10` or `db.internal` | Required, e.g. `5432` |
| HTTP | `https://intranet.example.test/health` | Included in URL |
| DNS | `internal.example.test` | Not used |

Only add hosts and URLs within an authorized monitoring scope. HTTP checks make outbound requests from the NetPulse server, so treat dashboard access as privileged.

## API overview

API endpoints, dashboard and documentation use the configured authentication setting. Static assets and `/healthz` are public. For POST and DELETE requests, include the header `X-NetPulse-Request: 1` (also available in Swagger UI).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/healthz` | Liveness probe |
| GET | `/api/summary` | Counts by status |
| GET | `/api/targets` | List configured targets |
| POST | `/api/targets` | Add a target |
| DELETE | `/api/targets/{id}` | Remove a target and its history |
| POST | `/api/targets/{id}/check` | Run a manual check |
| GET | `/api/targets/{id}/history` | Read recent check history |
| GET | `/api/alerts` | Read recent outage and recovery events |

Example target payload:

```json
{
  "name": "Core switch",
  "kind": "tcp",
  "address": "192.168.1.2",
  "port": 22,
  "interval_seconds": 30
}
```

OpenAPI documentation is served at `/docs`. Example manual check (curl prompts for the password):

```bash
curl -u admin -H 'X-NetPulse-Request: 1' -X POST http://127.0.0.1:8080/api/targets/1/check
```

Swagger UI loads its UI assets from a CDN, so it requires network access to render in the browser. The monitoring dashboard itself has no external assets.

### Upgrade from 0.1.0

Stop the service and back up the SQLite database first. Set a unique ASCII password (the old sample password is now rejected when authentication is enabled). Existing tables are preserved and the incident table is created on startup. Clients making changes must send the write header shown above. The default retention policy is applied per target after its next check; older results beyond the configured limit are removed. Historical checks are not retroactively converted to incidents.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `NETPULSE_DATABASE_URL` | `sqlite:///./data/netpulse.db` | SQLAlchemy database URL |
| `NETPULSE_AUTH_ENABLED` | `false` | Enable HTTP Basic authentication |
| `NETPULSE_USERNAME` | `admin` | Dashboard/API username |
| `NETPULSE_PASSWORD` | empty | Password; required when authentication is enabled (minimum 16 ASCII characters) |
| `NETPULSE_POLLER_ENABLED` | `true` | Enable automatic background checks |
| `NETPULSE_POLL_INTERVAL_SECONDS` | `5` | Scheduler tick interval |
| `NETPULSE_REQUEST_TIMEOUT_SECONDS` | `3` | Per-probe timeout |
| `NETPULSE_HISTORY_LIMIT` | `1000` | Maximum retained check results and incident events per target (each, 10–100000) |

## Development

```bash
python -m pip install -e '.[dev]'
ruff check .
pytest -q
```

The CI workflow tests supported Python versions and runs lint plus the unit/API test suite. Tests use mocked probes and a loopback TCP listener; they do not contact external systems.

## Architecture and limitations

See [docs/architecture.md](docs/architecture.md). Important current limitations:

- SQLite is suitable for a small single-instance deployment, not concurrent multi-worker scheduling.
- Run exactly one NetPulse application instance while the in-process scheduler is enabled; multiple workers would duplicate checks.
- ICMP depends on the platform's `ping` executable and its permissions.
- HTTP checks treat 2xx/3xx as up and other response codes as down; redirect destinations are not checked.
- Results and incident events are retained up to the configured per-target limit. Alerts are recorded locally; email, webhook and other delivery channels are not implemented.
- The scheduler executes checks sequentially, with manual checks serialized in the same process. Large inventories can delay checks. It is not a high-availability job queue.

## Security

Read [SECURITY.md](SECURITY.md) before deploying. NetPulse is an alpha and should not be exposed directly to the public internet.

## License

MIT. Maintained by Shayan Shahbazi.
