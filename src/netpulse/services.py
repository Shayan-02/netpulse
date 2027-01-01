import json
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from .models import AlertEvent, CheckResult, Notification, Target
from .probes import run_probe
from .scope import scoped_probe


async def perform_check(
    factory: sessionmaker[Session],
    target_id: int,
    timeout: float,
    history_limit: int,
    *,
    only_if_due: bool = False,
    settings=None,
) -> Target | None:
    # Never keep a database transaction open while waiting on the network.
    with factory() as db:
        target = db.get(Target, target_id)
        if target is None:
            return None
        if only_if_due and (
            not target.enabled
            or maintenance_active(target)
            or not target_is_due(target, datetime.now(UTC))
        ):
            return target
        kind, address, port = target.kind, target.address, target.port

    if settings and (settings.allowed_cidrs or kind in {"tls", "snmp"}):
        result = await scoped_probe(
            kind,
            address,
            port,
            timeout,
            settings.allowed_cidrs,
            settings.tls_warning_days,
            settings,
        )
    else:
        result = await run_probe(kind, address, port, timeout)
    checked_at = datetime.now(UTC)
    with factory() as db:
        target = db.get(Target, target_id)
        if target is None:
            return None
        target.status = result.status
        target.last_latency_ms = result.latency_ms
        target.last_message = result.message[:240]
        target.last_checked_at = checked_at
        db.add(
            CheckResult(
                target_id=target_id,
                status=result.status,
                latency_ms=result.latency_ms,
                message=result.message,
                checked_at=checked_at,
            )
        )
        previous_alert = db.scalar(
            select(AlertEvent.kind)
            .where(AlertEvent.target_id == target_id)
            .order_by(AlertEvent.id.desc())
            .limit(1)
        )
        # Unknown results do not close an incident or create duplicate alerts.
        if result.status == "down" and previous_alert != "outage":
            event = "outage"
        elif result.status == "up" and previous_alert == "outage":
            event = "recovery"
        else:
            event = None
        if event and not maintenance_active(target) and target.enabled:
            db.add(
                AlertEvent(
                    target_id=target_id,
                    kind=event,
                    message=result.message[:240],
                    created_at=checked_at,
                )
            )
            for channel in settings.notification_channels() if settings else ():
                db.add(
                    Notification(
                        channel=channel,
                        payload=json.dumps(
                            {
                                "kind": event,
                                "target_id": target.id,
                                "target_name": target.name,
                                "occurred_at": checked_at.isoformat(),
                            }
                        )
                    )
                )
        db.flush()
        for model in (CheckResult, AlertEvent):
            stale = (
                select(model.id)
                .where(model.target_id == target_id)
                .order_by(model.id.desc())
                .offset(history_limit)
            )
            db.execute(delete(model).where(model.id.in_(stale)))
        db.commit()
        db.refresh(target)
        return target


def target_is_due(target: Target, now: datetime) -> bool:
    if target.last_checked_at is None:
        return True
    last_checked = target.last_checked_at
    if last_checked.tzinfo is None:
        last_checked = last_checked.replace(tzinfo=UTC)
    return (now - last_checked).total_seconds() >= target.interval_seconds


def maintenance_active(target: Target, now=None) -> bool:
    until = target.maintenance_until
    if until is None:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return until > (now or datetime.now(UTC))
