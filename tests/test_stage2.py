import asyncio
import json

import httpx
import pyotp
from cryptography.fernet import Fernet
from sqlalchemy import select
from test_flagship import AUTH, add, client

from netpulse.config import Settings
from netpulse.db import build_engine, build_session_factory
from netpulse.migrations import migrate
from netpulse.models import AuthGrant, AuthUser, Notification, RecoveryCode
from netpulse.notifications import deliver_pending
from netpulse.probes import ProbeResult


def test_mfa_lifecycle_and_recovery(monkeypatch):
    now = 1800000000
    monkeypatch.setattr("netpulse.mfa.time.time", lambda: now)
    payload = {"username": AUTH[0], "password": AUTH[1]}
    with client(
        auth_enabled=True,
        password=AUTH[1],
        cookie_secure=False,
        mfa_key=Fernet.generate_key().decode(),
    ) as c:
        assert c.post("/api/auth/login", json=payload).status_code == 200
        token = c.post("/api/auth/tokens", json={"label": "old"}).json()["token"]
        bearer = {"Authorization": f"Bearer {token}"}
        assert c.post("/api/auth/mfa/enroll", json=payload, headers=bearer).status_code == 403
        setup = c.post("/api/auth/mfa/enroll", json=payload)
        assert setup.headers["Cache-Control"] == "no-store"
        secret = setup.json()["secret"]
        totp = pyotp.TOTP(secret)
        code = totp.at(now)
        confirmed = c.post("/api/auth/mfa/confirm", json={**payload, "code": code})
        assert confirmed.status_code == 200, confirmed.text
        codes = confirmed.json()["recovery_codes"]
        assert len(set(codes)) == 8
        with c.app.state.session_factory() as db:
            user = db.scalar(select(AuthUser))
            assert secret not in user.mfa_secret
            assert not list(db.scalars(select(AuthGrant)))
            assert all(r.digest not in codes for r in db.scalars(select(RecoveryCode)))
        assert c.get("/api/auth/me", headers=bearer).status_code == 401
        assert c.get("/api/auth/me", auth=AUTH).status_code == 401
        assert c.post("/api/auth/login", json=payload).status_code == 401
        assert c.post("/api/auth/login", json={**payload, "code": code}).status_code == 401
        now += 60
        assert c.post("/api/auth/login", json={**payload, "code": totp.at(now)}).status_code == 200
        assert c.get("/api/auth/mfa").json()["enabled"]
        assert c.post("/api/auth/logout").status_code == 200
        assert c.post("/api/auth/login", json={**payload, "code": codes[0]}).status_code == 200
        assert c.post("/api/auth/login", json={**payload, "code": codes[0]}).status_code == 401
        assert (
            c.post("/api/auth/mfa/disable", json={**payload, "code": codes[1]}).status_code == 200
        )
        assert c.post("/api/auth/login", json=payload).status_code == 200
        assert not c.get("/api/auth/mfa").json()["enabled"]
        assert c.get("/api/auth/me", auth=AUTH).status_code == 200


def test_credential_validation_no_echo_and_dashboard_redirect():
    with client(auth_enabled=True, password=AUTH[1], cookie_secure=False) as c:
        r = c.post("/api/auth/login", json={"username": "", "password": "do-not-echo"})
        assert r.status_code == 422 and "do-not-echo" not in r.text
        r = c.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        assert not c.post(
            "/api/auth/mfa/enroll",
            auth=AUTH,
            json={
                "password": AUTH[1],
            },
        ).is_success


def test_notification_channels_independent_and_retries(monkeypatch):
    async def probe(*args):
        return ProbeResult("down", None, "test")

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    settings = Settings(
        database_url="sqlite:///:memory:",
        poller_enabled=False,
        webhook_url="https://example.test/hook",
        telegram_token="123456:fake-token",
        telegram_chat_id="test",
        smtp_host="smtp.example.test",
        smtp_from="a@example.test",
        smtp_to="b@example.test",
    )
    engine = build_engine(settings.database_url)
    migrate(engine)
    factory = build_session_factory(engine)
    payload = json.dumps(
        {
            "kind": "down",
            "target_id": 1,
            "target_name": "router",
            "occurred_at": "test",
        }
    )
    with factory() as db:
        db.add_all(
            Notification(channel=ch, payload=payload) for ch in settings.notification_channels()
        )
        db.commit()
    seen = []

    def transport(request):
        seen.append(request.url.host)
        if request.url.host == "api.telegram.org":
            assert json.loads(request.content)["chat_id"] == "test"
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(503)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "netpulse.notifications.httpx.AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(transport), **kw),
    )
    monkeypatch.setattr("netpulse.notifications.send_email", lambda *args: True)
    asyncio.run(deliver_pending(factory, settings))
    with factory() as db:
        statuses = {row.channel: row.status for row in db.scalars(select(Notification))}
        assert statuses == {"webhook": "pending", "telegram": "delivered", "email": "delivered"}
    assert set(seen) == {"api.telegram.org", "example.test"}
    engine.dispose()


def test_enqueue_all_channels(monkeypatch):
    async def probe(*args):
        return ProbeResult("down", None, "test")

    async def no_deliver(*args):
        return None

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    monkeypatch.setattr("netpulse.main.deliver_pending", no_deliver)
    with client(
        webhook_url="https://example.test/hook",
        telegram_token="123456:fake-token",
        telegram_chat_id="test",
        smtp_host="smtp.example.test",
        smtp_from="a@example.test",
        smtp_to="b@example.test",
    ) as c:
        target = add(c, "Router")
        assert c.post(f"/api/targets/{target}/check").is_success
        with c.app.state.session_factory() as db:
            rows = list(db.scalars(select(Notification)))
            assert {r.channel for r in rows} == {"webhook", "telegram", "email"}
            assert all("fake-token" not in row.payload for row in rows)


def test_mfa_missing_key_fails_closed(tmp_path):
    path = tmp_path / "mfa.db"
    opts = {
        "auth_enabled": True,
        "password": AUTH[1],
        "cookie_secure": False,
        "database_url": f"sqlite:///{path}",
    }
    credentials = {"username": AUTH[0], "password": AUTH[1]}
    with client(**opts, mfa_key=Fernet.generate_key().decode()) as c:
        secret = c.post("/api/auth/mfa/enroll", auth=AUTH, json=credentials).json()["secret"]
        result = c.post(
            "/api/auth/mfa/confirm",
            auth=AUTH,
            json={
                **credentials,
                "code": pyotp.TOTP(secret).now(),
            },
        )
        assert result.status_code == 200
        code = result.json()["recovery_codes"][0]
    with client(**opts) as c:
        assert c.get("/api/auth/me", auth=AUTH).status_code == 401
        assert c.post("/api/auth/login", json={**credentials, "code": code}).status_code == 503


def test_v3_schema_upgrade_preserves_accounts_and_outbox(tmp_path):
    from sqlalchemy import text

    engine = build_engine(f"sqlite:///{tmp_path / 'old.db'}")
    migrate(engine)
    with engine.begin() as conn:
        for column in ("mfa_secret", "mfa_pending", "mfa_counter", "auth_version"):
            conn.execute(text(f"ALTER TABLE auth_users DROP COLUMN {column}"))
        conn.execute(text("ALTER TABLE notifications DROP COLUMN channel"))
        conn.execute(text("DELETE FROM schema_revisions WHERE version = 4"))
        conn.execute(
            text(
                "INSERT INTO auth_users (username,password_hash,role,enabled) "
                "VALUES ('old','hash','viewer',1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO notifications (payload,attempts,next_attempt_at,status) "
                "VALUES ('{}',1,CURRENT_TIMESTAMP,'pending')"
            )
        )
    migrate(engine)
    migrate(engine)
    with build_session_factory(engine)() as db:
        user = db.scalar(select(AuthUser))
        job = db.scalar(select(Notification))
        assert user.username == "old" and user.mfa_secret is None and user.auth_version == 0
        assert job.channel == "webhook" and job.attempts == 1
    engine.dispose()
