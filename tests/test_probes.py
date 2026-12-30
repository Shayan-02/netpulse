import asyncio

import httpx

from netpulse.probes import run_probe


def test_http_reads_headers_without_following_redirects(monkeypatch):
    visits = []

    class UnreadBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise AssertionError("Probe must not read the response body")
            yield b""  # pragma: no cover

    async def handler(request):
        visits.append(str(request.url))
        return httpx.Response(
            302, headers={"Location": "https://elsewhere.test/"}, stream=UnreadBody()
        )

    original = httpx.AsyncClient

    def client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("netpulse.probes.httpx.AsyncClient", client)
    result = asyncio.run(run_probe("http", "https://service.test/", None, 2))
    assert result.status == "up"
    assert result.message == "HTTP 302"
    assert visits == ["https://service.test/"]


def test_http_timeout_is_bounded(monkeypatch):
    async def handler(_request):
        await asyncio.sleep(10)
        return httpx.Response(200)

    original = httpx.AsyncClient

    def client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("netpulse.probes.httpx.AsyncClient", client)
    result = asyncio.run(run_probe("http", "https://service.test/", None, 0.02))
    assert result.status == "down"
    assert result.message == "HTTP request timed out"


def test_tcp_against_loopback():
    async def exercise():
        async def connected(_reader, writer):
            writer.close()
            await writer.wait_closed()

        async with await asyncio.start_server(connected, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            return await run_probe("tcp", "127.0.0.1", port, 2)

    result = asyncio.run(exercise())
    assert result.status == "up"
    assert result.latency_ms is not None


def test_ping_without_executable(monkeypatch):
    monkeypatch.setattr("netpulse.probes.shutil.which", lambda _: None)
    result = asyncio.run(run_probe("ping", "127.0.0.1", None, 1))
    assert result.status == "unknown"
