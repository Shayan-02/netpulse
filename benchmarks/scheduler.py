"""Reproducible scheduler + SQLite benchmark; zero live network requests."""

import argparse
import asyncio
import json
import platform
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import func, select

from netpulse.config import Settings
from netpulse.coordinator import Coordinator
from netpulse.db import build_engine, build_session_factory
from netpulse.migrations import migrate
from netpulse.models import CheckResult, Target
from netpulse.probes import ProbeResult


async def run_trial(target_count, concurrency, delay_ms):
    with tempfile.TemporaryDirectory(prefix="netpulse-bench-") as directory:
        path = Path(directory) / "benchmark.sqlite"
        settings = Settings.model_construct(
            database_url=f"sqlite:///{path}",
            poller_enabled=False,
            max_concurrent_checks=concurrency,
        )
        engine = build_engine(settings.database_url)
        try:
            migrate(engine)
            factory = build_session_factory(engine)
            with factory() as db:
                db.add_all(
                    Target(
                        name=f"synthetic-{i}",
                        kind="tcp",
                        address="benchmark.example.test",
                        port=443,
                        interval_seconds=60,
                    )
                    for i in range(target_count)
                )
                db.commit()

            running = peak = 0

            async def simulated_probe(*args, **kwargs):
                nonlocal running, peak
                running += 1
                peak = max(peak, running)
                try:
                    await asyncio.sleep(delay_ms / 1000)
                    return ProbeResult("up", float(delay_ms), "synthetic probe")
                finally:
                    running -= 1

            coordinator = Coordinator(factory, settings)
            # Replace both network paths defensively; all scheduling, transactions,
            # target updates and retention queries still execute real production code.
            with (
                patch("netpulse.services.run_probe", simulated_probe),
                patch("netpulse.services.scoped_probe", simulated_probe),
            ):
                started = time.perf_counter()
                await coordinator.cycle()
                elapsed = time.perf_counter() - started
            with factory() as db:
                samples = db.scalar(select(func.count()).select_from(CheckResult))
                up = db.scalar(select(func.count()).where(Target.status == "up"))
            if samples != target_count or up != target_count or peak > concurrency:
                raise RuntimeError("Benchmark correctness invariant failed")
            return elapsed, peak
        finally:
            engine.dispose()


async def measure(sizes, concurrencies, delay_ms, repeats):
    rows = []
    for size in sizes:
        for concurrency in concurrencies:
            timings, peaks = [], []
            for _ in range(repeats):
                elapsed, peak = await run_trial(size, concurrency, delay_ms)
                timings.append(elapsed)
                peaks.append(peak)
            median = statistics.median(timings)
            rows.append(
                {
                    "targets": size,
                    "concurrency_limit": concurrency,
                    "peak_observed": max(peaks),
                    "median_cycle_s": round(median, 4),
                    "checks_per_second": round(size / median, 2),
                    "trial_seconds": [round(x, 4) for x in timings],
                    "persisted_checks_per_trial": size,
                }
            )
    return {
        "benchmark": "synthetic scheduler with file-backed SQLite",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "sqlite": sqlite3.sqlite_version,
        "simulated_probe_delay_ms": delay_ms,
        "repeats": repeats,
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", nargs="+", type=int, default=[10, 100, 500])
    parser.add_argument("--concurrency", nargs="+", type=int, default=[1, 10])
    parser.add_argument("--delay-ms", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if not (
        all(1 <= n <= 2000 for n in args.targets)
        and all(1 <= n <= 50 for n in args.concurrency)
        and 1 <= args.delay_ms <= 1000
        and 1 <= args.repeats <= 10
    ):
        parser.error("Use bounded positive sizes, concurrency, delay and repeats")
    print(
        json.dumps(
            asyncio.run(measure(args.targets, args.concurrency, args.delay_ms, args.repeats)),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
