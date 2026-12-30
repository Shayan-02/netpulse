from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .models import CheckResult, Target
from .probes import run_probe


async def perform_check(db: Session, target: Target, timeout: float) -> Target:
    result = await run_probe(target.kind, target.address, target.port, timeout)
    checked_at = datetime.now(timezone.utc)
    target.status = result.status
    target.last_latency_ms = result.latency_ms
    target.last_message = result.message[:240]
    target.last_checked_at = checked_at
    db.add(
        CheckResult(
            target_id=target.id,
            status=result.status,
            latency_ms=result.latency_ms,
            message=result.message,
            checked_at=checked_at,
        )
    )
    db.commit()
    db.refresh(target)
    return target


def target_is_due(target: Target, now: datetime) -> bool:
    if target.last_checked_at is None:
        return True
    last_checked = target.last_checked_at
    if last_checked.tzinfo is None:
        last_checked = last_checked.replace(tzinfo=timezone.utc)
    return (now - last_checked).total_seconds() >= target.interval_seconds
