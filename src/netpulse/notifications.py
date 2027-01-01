"""Persistent, bounded delivery attempts; secrets are never included in queued payloads."""

import asyncio
import hashlib
import hmac
import json
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy import delete, select

from .models import Notification


def message_text(payload, ident):
    event = json.loads(payload)
    return (
        f"NetPulse: {event['kind']} — {event['target_name']}\n"
        f"Target #{event['target_id']} | {event['occurred_at']}\nDelivery #{ident}"
    )


def send_email(settings, payload, ident):
    email = EmailMessage()
    email["From"] = settings.smtp_from
    email["To"] = settings.smtp_to
    email["Subject"] = "NetPulse monitoring event"
    email.set_content(message_text(payload, ident))
    context = ssl.create_default_context()
    if settings.smtp_mode == "tls":
        server = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=5, context=context
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5)
    with server:
        if settings.smtp_mode == "starttls":
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        return not server.send_message(email)


async def deliver(client, settings, channel, payload, ident):
    if channel == "email":
        return await asyncio.to_thread(send_email, settings, payload, ident)
    if channel == "telegram":
        # Telegram bot endpoint is fixed; monitoring targets cannot control the destination.
        response = await client.post(
            "https://api.telegram.org/bot" + settings.telegram_token + "/sendMessage",
            json={"chat_id": settings.telegram_chat_id, "text": message_text(payload, ident)},
        )
        if not response.is_success:
            return False
        body = response.json()
        return isinstance(body, dict) and body.get("ok") is True
    headers = {"Content-Type": "application/json", "X-NetPulse-Delivery": str(ident)}
    if settings.webhook_secret:
        signature = hmac.new(
            settings.webhook_secret.encode(), payload.encode(), hashlib.sha256
        ).hexdigest()
        headers["X-NetPulse-Signature"] = "sha256=" + signature
    async with client.stream(
        "POST", settings.webhook_url, content=payload, headers=headers
    ) as response:
        return 200 <= response.status_code < 300


async def deliver_pending(factory, settings):
    channels = settings.notification_channels()
    if not channels:
        return
    now = datetime.now(UTC)
    with factory() as db:
        jobs = [
            (j.id, j.payload, j.attempts, j.channel)
            for j in db.scalars(
                select(Notification)
                .where(
                    Notification.status == "pending",
                    Notification.next_attempt_at <= now,
                    Notification.channel.in_(channels),
                )
                .order_by(Notification.id)
                .limit(20)
            )
        ]
    async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client:
        for ident, payload, attempts, channel in jobs:
            success = False
            try:
                success = await deliver(client, settings, channel, payload, ident)
            except (httpx.HTTPError, OSError, smtplib.SMTPException, ValueError, KeyError):
                # Provider URLs, SMTP credentials and response bodies may contain secrets.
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
