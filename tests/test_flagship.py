import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from netpulse.config import Settings
from netpulse.coordinator import Coordinator
from netpulse.db import build_engine, build_session_factory
from netpulse.main import create_app
from netpulse.migrations import migrate
from netpulse.models import AuthGrant, AuthUser, Notification, Target
from netpulse.notifications import deliver_pending
from netpulse.probes import ProbeResult
from netpulse.scope import scoped_probe

AUTH = ("admin", "unique-test-password")
HEADERS = {"X-NetPulse-Request": "1"}


def client(**settings):
    values = dict(database_url="sqlite:///:memory:", poller_enabled=False, auth_enabled=False)
    values.update(settings)
    return TestClient(create_app(Settings(**values)), headers=HEADERS)


def add(c, name, auth=None, **extra):
    result = c.post(
        "/api/targets",
        auth=auth,
        json={
            "name": name,
            "kind": "ping",
            "address": "127.0.0.1",
            **extra,
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def test_roles_sessions_tokens_and_audit():
    with client(auth_enabled=True, password=AUTH[1], cookie_secure=False) as c:
        viewer = c.post(
            "/api/auth/users",
            auth=AUTH,
            json={
                "username": "reader",
                "password": "viewer-test-password",
                "role": "viewer",
            },
        )
        assert viewer.status_code == 201
        created = c.post(
            "/api/auth/login",
            json={
                "username": "reader",
                "password": "viewer-test-password",
            },
        )
        assert created.status_code == 200 and "HttpOnly" in created.headers["set-cookie"]
        assert c.get("/api/auth/me").json()["role"] == "viewer"
        assert (
            c.post(
                "/api/targets", json={"name": "Test", "kind": "ping", "address": "127.0.0.1"}
            ).status_code
            == 403
        )
        assert c.post("/api/auth/tokens", json={"label": "bad", "role": "admin"}).status_code == 403
        token = c.post("/api/auth/tokens", json={"label": "read", "role": "viewer"})
        assert token.status_code == 201
        raw = token.json()["token"]
        tid = token.json()["id"]
        assert c.get("/api/auth/tokens").json()[0]["id"] == tid
        assert raw not in c.get("/api/auth/tokens").text
        with c.app.state.session_factory() as db:
            assert all(
                u.password_hash.startswith("$argon2id$") for u in db.scalars(select(AuthUser))
            )
            assert all(g.digest != raw for g in db.scalars(select(AuthGrant)))
        assert c.post("/api/auth/logout").status_code == 200
        assert c.get("/api/targets").status_code == 401
        bearer = {"Authorization": f"Bearer {raw}"}
        assert c.get("/api/targets", headers=bearer).status_code == 200
        assert (
            c.post("/api/auth/tokens", headers=bearer, json={"label": "renew"}).status_code == 403
        )
        assert (
            c.delete(f"/api/auth/tokens/{tid}", auth=("reader", "viewer-test-password")).status_code
            == 204
        )
        assert c.get("/api/targets", headers=bearer).status_code == 401
        assert c.get("/api/auth/audit", auth=AUTH).status_code == 200


def test_expired_tokens_and_rate_limit():
    with client(auth_enabled=True, password=AUTH[1]) as c:
        token = c.post("/api/auth/tokens", auth=AUTH, json={"label": "temp"}).json()
        with c.app.state.session_factory() as db:
            grant = db.get(AuthGrant, token["id"])
            grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()
        assert (
            c.get("/api/targets", headers={"Authorization": "Bearer " + token["token"]}).status_code
            == 401
        )
        for _ in range(5):
            assert c.get("/api/targets", auth=("admin", "incorrect")).status_code == 401
        assert c.get("/api/targets", auth=AUTH).status_code == 429


def test_topology_cycle_outage_and_update(monkeypatch):
    async def probe(*args):
        return ProbeResult("down", 10.0, "test")

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    with client() as c:
        router, server, api = [add(c, v) for v in ("Router", "Server", "API")]
        assert (
            c.put(
                f"/api/targets/{server}/dependencies", json={"upstream_ids": [router]}
            ).status_code
            == 200
        )
        assert (
            c.put(f"/api/targets/{api}/dependencies", json={"upstream_ids": [server]}).status_code
            == 200
        )
        assert (
            c.put(f"/api/targets/{router}/dependencies", json={"upstream_ids": [api]}).status_code
            == 409
        )
        for target in (router, server, api):
            assert c.post(f"/api/targets/{target}/check").status_code == 200
        incidents = {row["target_id"]: row for row in c.get("/api/incidents").json()}
        assert incidents[api]["candidate_root_ids"] == [router]
        assert incidents[api]["correlated"] is True
        stats = c.get(f"/api/targets/{server}/statistics").json()
        assert stats["availability_percent"] == 0 and stats["samples"] == 1
        updated = c.patch(f"/api/targets/{server}", json={"enabled": False, "group_name": "Office"})
        assert updated.status_code == 200 and updated.json()["group_name"] == "Office"
        assert c.patch(f"/api/targets/{server}", json={"address": "127.0.0.2"}).status_code == 409
        assert server not in {row["target_id"] for row in c.get("/api/incidents").json()}


def test_bounded_parallelism_and_maintenance(monkeypatch):
    active = maximum = count = 0

    async def probe(*args):
        nonlocal active, maximum, count
        active += 1
        maximum = max(maximum, active)
        count += 1
        await asyncio.sleep(0.02)
        active -= 1
        return ProbeResult("up", 1.0, "test")

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    settings = Settings(
        database_url="sqlite:///:memory:", max_concurrent_checks=3, auth_enabled=False
    )
    engine = build_engine(settings.database_url)
    migrate(engine)
    factory = build_session_factory(engine)
    with factory() as db:
        db.add_all([Target(name=str(i), kind="ping", address="127.0.0.1") for i in range(8)])
        db.add(Target(name="Paused", kind="ping", address="127.0.0.1", enabled=False))
        db.add(
            Target(
                name="Maintenance",
                kind="ping",
                address="127.0.0.1",
                maintenance_until=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()

    async def exercise():
        await Coordinator(factory, settings).cycle()

    asyncio.run(exercise())
    assert maximum == 3 and count == 8
    engine.dispose()


def test_destination_scope_denies_and_pins(monkeypatch):
    calls = []

    async def probe(*args, **kwargs):
        calls.append(kwargs)
        return ProbeResult("up", 1.0, "test")

    monkeypatch.setattr("netpulse.probes.run_probe", probe)
    result = asyncio.run(scoped_probe("tcp", "192.0.2.1", 443, 1, "127.0.0.0/8"))
    assert result.status == "unknown" and calls == []
    result = asyncio.run(scoped_probe("tcp", "127.0.0.1", 443, 1, "127.0.0.0/8"))
    assert result.status == "up" and calls[0]["pinned_ip"] == "127.0.0.1"


def test_http_pin_preserves_original_authority(monkeypatch):
    from netpulse.probes import run_probe

    async def handler(request):
        assert request.url.host == "192.0.2.1"
        assert request.headers["Host"] == "example.test"
        assert request.extensions["sni_hostname"] == "example.test"
        return httpx.Response(200)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "netpulse.probes.httpx.AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(handler), **kw),
    )
    result = asyncio.run(run_probe("http", "https://example.test/", None, 1, pinned_ip="192.0.2.1"))
    assert result.status == "up"


def test_webhook_outbox_and_delivery(monkeypatch):
    async def probe(*args):
        return ProbeResult("down", None, "test")

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    settings = Settings(
        database_url="sqlite:///:memory:",
        poller_enabled=False,
        webhook_url="https://example.test/hook",
        webhook_secret="test-only-secret",
    )
    engine = build_engine(settings.database_url)
    migrate(engine)
    factory = build_session_factory(engine)
    with factory() as db:
        db.add(Target(name="Service", kind="ping", address="127.0.0.1"))
        db.commit()

    async def handler(request):
        assert request.headers["X-NetPulse-Signature"].startswith("sha256=")
        assert request.headers["X-NetPulse-Delivery"]
        return httpx.Response(204)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "netpulse.notifications.httpx.AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(handler), **kw),
    )

    async def exercise():
        await Coordinator(factory, settings).check(1)
        await deliver_pending(factory, settings)

    asyncio.run(exercise())
    with factory() as db:
        job = db.scalar(select(Notification))
        assert job.status == "delivered" and job.attempts == 1
    engine.dispose()


def test_migration_existing_data(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'old.db'}")
    migrate(engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO targets (name,kind,address,interval_seconds,enabled,status,"
                "created_at,group_name) "
                "VALUES ('old','ping','127.0.0.1',30,1,'up',CURRENT_TIMESTAMP,'')"
            )
        )
        conn.execute(text("ALTER TABLE targets DROP COLUMN group_name"))
        conn.execute(text("ALTER TABLE targets DROP COLUMN maintenance_until"))
        conn.execute(text("DELETE FROM schema_revisions"))
    migrate(engine)
    migrate(engine)
    with build_session_factory(engine)() as db:
        target = db.scalar(select(Target))
        assert target.name == "old" and target.group_name == ""
    engine.dispose()


def test_snmp_probe_dispatched_only_with_scope(monkeypatch):
    async def snmp(address, port, timeout, settings):
        assert address == "127.0.0.1"
        return ProbeResult("up", 1, "SNMP test")

    monkeypatch.setattr("netpulse.snmp.check_snmp", snmp)
    result = asyncio.run(scoped_probe("snmp", "127.0.0.1", 161, 1, "127.0.0.0/8"))
    assert result.status == "up"
    denied = asyncio.run(scoped_probe("snmp", "127.0.0.1", 161, 1, ""))
    assert denied.status == "unknown"
