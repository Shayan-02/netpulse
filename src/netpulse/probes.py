import asyncio
import platform
import shutil
import time
from contextlib import suppress
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class ProbeResult:
    status: str
    latency_ms: float | None
    message: str


async def _ping(address: str, timeout: float) -> ProbeResult:
    executable = shutil.which("ping")
    if executable is None:
        return ProbeResult("unknown", None, "The system ping utility is not installed")

    system = platform.system().lower()
    if system == "windows":
        command = [executable, "-n", "1", "-w", str(max(1, int(timeout * 1000))), address]
    elif system == "darwin":
        command = [executable, "-c", "1", "-W", str(max(1, int(timeout * 1000))), address]
    else:
        command = [executable, "-c", "1", "-W", str(max(1, int(timeout + 0.999))), address]

    started = time.perf_counter()
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            return_code = await asyncio.wait_for(process.wait(), timeout=timeout + 1)
        except TimeoutError:
            return ProbeResult("down", None, "Ping timed out")
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
    except (OSError, ValueError):
        return ProbeResult("unknown", None, "Could not start the system ping utility")

    elapsed = round((time.perf_counter() - started) * 1000, 2)
    if return_code == 0:
        return ProbeResult("up", elapsed, "ICMP echo reply received")
    return ProbeResult("down", elapsed, "No ICMP echo reply")


async def _tcp(address: str, port: int, timeout: float) -> ProbeResult:
    started = time.perf_counter()
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(address, port), timeout=timeout
        )
        writer.close()
        with suppress(OSError, TimeoutError):
            await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        return ProbeResult("up", elapsed, "TCP connection established")
    except (OSError, TimeoutError):
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        return ProbeResult("down", elapsed, "TCP connection failed or timed out")


async def _http(address: str, timeout: float) -> ProbeResult:
    started = time.perf_counter()
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                # Read only status/headers, never download the response body or follow redirects.
                async with client.stream("GET", address, follow_redirects=False) as response:
                    status_code = response.status_code
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        if 200 <= status_code < 400:
            return ProbeResult("up", elapsed, f"HTTP {status_code}")
        return ProbeResult("down", elapsed, f"HTTP {status_code}")
    except (httpx.TimeoutException, TimeoutError):
        return ProbeResult("down", None, "HTTP request timed out")
    except httpx.HTTPError:
        return ProbeResult("down", None, "HTTP request failed")


async def _dns(address: str, timeout: float) -> ProbeResult:
    started = time.perf_counter()
    loop = asyncio.get_running_loop()
    try:
        records = await asyncio.wait_for(loop.getaddrinfo(address, None, type=0), timeout=timeout)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        count = len({record[4][0] for record in records})
        return ProbeResult("up", elapsed, f"Resolved {count} address(es)")
    except (OSError, TimeoutError):
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        return ProbeResult("down", elapsed, "DNS resolution failed or timed out")


async def run_probe(kind: str, address: str, port: int | None, timeout: float) -> ProbeResult:
    if kind == "ping":
        return await _ping(address, timeout)
    if kind == "tcp" and port is not None:
        return await _tcp(address, port, timeout)
    if kind == "http":
        return await _http(address, timeout)
    if kind == "dns":
        return await _dns(address, timeout)
    return ProbeResult("unknown", None, "Unsupported monitor configuration")
