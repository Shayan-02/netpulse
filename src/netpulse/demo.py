"""Loopback-only, read-only demonstration with completely synthetic monitor data."""

from datetime import UTC, datetime, timedelta

from .models import AlertEvent, CheckResult, MonitorDependency, Target


def seed_demo(factory):
    now = datetime.now(UTC)
    inventory = [
        ("Edge gateway", "ping", "gateway.example.test", None, "Network", "up", 3.2),
        ("Core router", "ping", "router.example.test", None, "Network", "down", None),
        ("App gateway", "tcp", "app.example.test", 443, "Services", "down", None),
        ("Public website", "http", "https://web.example.test/", None, "Services", "up", 48.5),
        ("DNS resolver", "dns", "dns.example.test", None, "Network", "up", 12.4),
        ("TLS certificate", "tls", "web.example.test", 443, "Services", "up", 37.2),
        ("Database", "tcp", "db.example.test", 5432, "Services", "up", 8.6),
        ("New monitor", "ping", "new.example.test", None, "Network", "unknown", None),
    ]
    with factory() as db:
        targets = []
        for name, kind, address, port, group, state, latency in inventory:
            target = Target(
                name=name,
                kind=kind,
                address=address,
                port=port,
                group_name=group,
                status=state,
                last_latency_ms=latency,
                last_message="Synthetic demonstration sample",
                last_checked_at=now if state != "unknown" else None,
            )
            db.add(target)
            targets.append(target)
        db.flush()
        for idx, target in enumerate(targets):
            if target.status == "unknown":
                continue
            for sample in range(24):
                down = target.status == "down" and sample >= 19
                status = "down" if down else "up"
                base = target.last_latency_ms or 18.0
                latency = (
                    None if down else round(base * (0.83 + ((idx + sample * 3) % 7) * 0.06), 2)
                )
                if sample == 23 and not down:
                    latency = target.last_latency_ms
                db.add(
                    CheckResult(
                        target_id=target.id,
                        status=status,
                        latency_ms=latency,
                        message="Synthetic demonstration sample",
                        checked_at=now - timedelta(minutes=(23 - sample) * 5),
                    )
                )
            if target.status == "down":
                db.add(
                    AlertEvent(
                        target_id=target.id,
                        kind="outage",
                        message="Simulated service interruption",
                        created_at=now - timedelta(minutes=20),
                    )
                )
        db.add(MonitorDependency(target_id=targets[2].id, upstream_id=targets[1].id))
        db.commit()


def main(argv=None):
    """Serve the real dashboard locally; no configured monitoring is started."""
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080, help="Local port (default: 8080)")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be a valid TCP port")
    uvicorn.run("netpulse.main:create_demo_app", factory=True, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
