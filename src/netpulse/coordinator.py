"""Bounded concurrency, per-target serialization and scheduled due checks."""

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select

from .models import Target
from .services import maintenance_active, perform_check, target_is_due

logger = logging.getLogger("netpulse")


class Coordinator:
    def __init__(self, factory, settings):
        self.factory = factory
        self.settings = settings
        self.semaphore = asyncio.Semaphore(settings.max_concurrent_checks)
        # Bounded locks: collisions serialize independently but cannot leak memory.
        self.locks = [asyncio.Lock() for _ in range(256)]

    def lock_for(self, ident):
        return self.locks[ident % len(self.locks)]

    async def check(self, ident, only_if_due=False):
        async with self.lock_for(ident):
            async with self.semaphore:
                return await perform_check(
                    self.factory,
                    ident,
                    self.settings.request_timeout_seconds,
                    self.settings.history_limit,
                    only_if_due=only_if_due,
                    settings=self.settings,
                )

    async def cycle(self):
        now = datetime.now(UTC)
        with self.factory() as db:
            due = [
                t.id
                for t in db.scalars(select(Target).where(Target.enabled.is_(True)))
                if not maintenance_active(t, now) and target_is_due(t, now)
            ]
        # Keep the number of pending asyncio tasks bounded.
        batch_size = self.settings.max_concurrent_checks * 2
        for offset in range(0, len(due), batch_size):
            results = await asyncio.gather(
                *(
                    self.check(ident, only_if_due=True)
                    for ident in due[offset : offset + batch_size]
                ),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, Exception):
                    logger.error("A scheduled target check failed; it will be retried")
