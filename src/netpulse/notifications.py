"""Persistent, bounded webhook delivery attempts. No integration is enabled by default."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, select

from .models import Notification


async def deliver_pending(factory, settings):
    if not settings.webhook_url:
        return
    now = datetime.now(UTC)
    with factory() as db:
        jobs = [
            (j.id, j.payload, j.attempts)
            for j in db.scalars(
                select(Notification)
                .where(Notification.status == "pending", Notification.next_attempt_at <= now)
                .order_by(Notification.id)
                .limit(20)
            )
        ]
    async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client:
        for ident, payload, attempts in jobs:
            headers = {"Content-Type": "application/json", "X-NetPulse-Delivery": str(ident)}
            if settings.webhook_secret:
                signature = hmac.new(
                    settings.webhook_secret.encode(), payload.encode(), hashlib.sha256
                ).hexdigest()
                headers["X-NetPulse-Signature"] = "sha256=" + signature
            success = False
            try:
                async with client.stream(
                    "POST", settings.webhook_url, content=payload, headers=headers
                ) as response:
                    success = 200 <= response.status_code < 300
            except httpx.HTTPError:
                pass
            with factory() as db:
                job = db.get(Notification, ident)
                if job:
                    job.attempts = attempts + 1
                    job.status = (
                        "delivered" if success else "failed" if job.attempts >= 5 else "pending"
                    )
                    job.next_attempt_at = datetime.now(UTC) + timedelta(
                        seconds=min(3600, 30 * 2**attempts)
                    )
                    db.commit()
    with factory() as db:
        stale = (
            select(Notification.id)
            .where(Notification.status != "pending")
            .order_by(Notification.id.desc())
            .offset(settings.history_limit)
        )
        db.execute(delete(Notification).where(Notification.id.in_(stale)))
        db.commit()
