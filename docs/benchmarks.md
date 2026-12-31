# Scheduler benchmark

Use the reproducible, offline benchmark to assess scheduler and persistence
overhead without contacting external systems.

```bash
python -m pip install -e .
python benchmarks/scheduler.py --targets 10 100 500 --concurrency 1 10 --delay-ms 20 --repeats 3
```

The benchmark uses a fresh temporary **file-backed SQLite database** per trial,
a deterministic 20 ms simulated async probe, the production Coordinator and
real check-result transactions. Both network paths are replaced with synthetic
ones. A trial fails unless every target produces a persisted successful check
and observed concurrency stays within its configured limit. Initialization and
target seeding are outside the timed interval.

## Reference run

Measured in a shared Linux x86_64 execution environment with Python 3.12.16 and
SQLite 3.55.0; median of three trials per scenario. Raw timings and environment
metadata are in [reference-result.json](../benchmarks/reference-result.json).

| Targets | Sequential (1) | Concurrent (10) | Concurrent checks/s |
| ---: | ---: | ---: | ---: |
| 10 | 0.2273 s | 0.0385 s | 259.54 |
| 100 | 2.3183 s | 0.3739 s | 267.49 |
| 500 | 11.7100 s | 1.7498 s | 285.74 |

In this synthetic workload, concurrency 10 completed the 500-target cycle
about 6.7 times faster than concurrency 1. All 500 check results were written
in each trial. **These are not live-network capacity guarantees or an SLA.**
Actual throughput depends on probe latency, timeout distribution, disk, host
resources, history depth and concurrent dashboard activity. This benchmark does
not measure real DNS, ICMP, HTTP, SNMP, TLS, multi-worker behavior, RAM usage,
or time-weighted availability.

CI runs a small correctness smoke benchmark, not a timing threshold. For a
deployment decision, rerun with representative authorized staging fixtures
and report the actual hardware and configuration.
