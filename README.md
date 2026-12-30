# NetPulse

**A lightweight, agentless network and service monitoring dashboard.**

NetPulse is an early alpha for operators who need a small, self-hostable view of the availability of servers and services they are authorized to monitor. It checks explicitly registered targets; it does not perform network discovery or broad port scans.

## What is included in 0.1.0

- **Ping:** one bounded ICMP echo attempt using the operating system's `ping` utility.
- **TCP:** connection checks for a specified host and port.
- **HTTP(S):** GET checks with redirect support and a bounded timeout.
- **DNS:** hostname resolution checks.
- **Dashboard:** current state, latency, last check, and manual check controls.
- **History:** timestamped results stored in SQLite.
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

All endpoints except `/healthz` use the configured authentication setting.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/healthz` | Liveness probe |
| GET | `/api/summary` | Counts by status |
| GET | `/api/targets` | List configured targets |
| POST | `/api/targets` | Add a target |
| DELETE | `/api/targets/{id}` | Remove a target and its history |
| POST | `/api/targets/{id}/check` | Run a manual check |
| GET | `/api/targets/{id}/history` | Read recent check history |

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

OpenAPI documentation is served at `/docs`.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `NETPULSE_DATABASE_URL` | `sqlite:///./data/netpulse.db` | SQLAlchemy database URL |
| `NETPULSE_AUTH_ENABLED` | `false` | Enable HTTP Basic authentication |
| `NETPULSE_USERNAME` | `admin` | Dashboard/API username |
| `NETPULSE_PASSWORD` | empty | Password; required when authentication is enabled (minimum 16 characters) |
| `NETPULSE_POLLER_ENABLED` | `true` | Enable automatic background checks |
| `NETPULSE_POLL_INTERVAL_SECONDS` | `5` | Scheduler tick interval |
| `NETPULSE_REQUEST_TIMEOUT_SECONDS` | `3` | Per-probe timeout |

## Development

```bash
python -m pip install -e '.[dev]'
ruff check .
pytest -q
```

The CI workflow tests supported Python versions and runs lint plus the unit/API test suite. Tests mock network probes; they do not contact external systems.

## Architecture and limitations

See [docs/architecture.md](docs/architecture.md). Important current limitations:

- SQLite is suitable for a small single-instance deployment, not concurrent multi-worker scheduling.
- Run exactly one NetPulse application instance while the in-process scheduler is enabled; multiple workers would duplicate checks.
- ICMP depends on the platform's `ping` executable and its permissions.
- HTTP checks currently treat 2xx/3xx as up and other response codes as down.
- Results are retained until a target is deleted; retention policies and alert integrations are not included yet.
- The scheduler is best-effort and is not a high-availability job queue.

## Security

Read [SECURITY.md](SECURITY.md) before deploying. NetPulse is an alpha and should not be exposed directly to the public internet.

## License

MIT. Maintained by Shayan Shahbazi.
