from fastapi.testclient import TestClient

from netpulse.config import Settings
from netpulse.main import create_app
from netpulse.probes import ProbeResult


def make_client(**overrides):
    values = {
        "database_url": "sqlite:///:memory:",
        "auth_enabled": False,
        "poller_enabled": False,
    }
    values.update(overrides)
    config = Settings(**values)
    return TestClient(create_app(config), headers={"X-NetPulse-Request": "1"})


def test_health_endpoint_is_public():
    with make_client() as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_and_list_target():
    with make_client() as client:
        created = client.post(
            "/api/targets",
            json={
                "name": "Core switch",
                "kind": "tcp",
                "address": "192.168.1.2",
                "port": 22,
                "interval_seconds": 30,
            },
        )
        assert created.status_code == 201
        assert created.json()["status"] == "unknown"
        listed = client.get("/api/targets")
    assert len(listed.json()) == 1
    assert listed.json()[0]["name"] == "Core switch"


def test_tcp_monitor_requires_port():
    with make_client() as client:
        response = client.post(
            "/api/targets", json={"name": "Database", "kind": "tcp", "address": "db.internal"}
        )
    assert response.status_code == 422


def test_manual_check_persists_history(monkeypatch):
    async def fake_probe(kind, address, port, timeout):
        return ProbeResult("up", 4.2, "TCP connection established")

    monkeypatch.setattr("netpulse.services.run_probe", fake_probe)
    with make_client() as client:
        created = client.post(
            "/api/targets",
            json={"name": "Web server", "kind": "tcp", "address": "web.internal", "port": 443},
        )
        target_id = created.json()["id"]
        checked = client.post(f"/api/targets/{target_id}/check")
        history = client.get(f"/api/targets/{target_id}/history")
        summary = client.get("/api/summary")
    assert checked.status_code == 200
    assert checked.json()["status"] == "up"
    assert len(history.json()) == 1
    assert summary.json()["up"] == 1


def test_delete_target_removes_it():
    with make_client() as client:
        created = client.post(
            "/api/targets", json={"name": "Router", "kind": "ping", "address": "192.168.1.1"}
        )
        target_id = created.json()["id"]
        deleted = client.delete(f"/api/targets/{target_id}")
        missing = client.get("/api/targets")
    assert deleted.status_code == 204
    assert missing.json() == []


def test_basic_auth_is_enforced():
    with make_client(
        auth_enabled=True, username="operator", password="long-test-password-123"
    ) as client:
        denied = client.get("/api/targets")
        allowed = client.get("/api/targets", auth=("operator", "long-test-password-123"))
    assert denied.status_code == 401
    assert allowed.status_code == 200


def test_outage_and_recovery_events_and_retention(monkeypatch):
    outcomes = iter(["up", "down", "down", "unknown", "down", "up"] + ["up"] * 8)

    async def probe(*args):
        return ProbeResult(next(outcomes), 1.0, "Test result")

    monkeypatch.setattr("netpulse.services.run_probe", probe)
    with make_client(history_limit=10) as client:
        target_id = client.post(
            "/api/targets",
            json={
                "name": "Local service",
                "kind": "tcp",
                "address": "localhost",
                "port": 8000,
            },
        ).json()["id"]
        for _ in range(14):
            assert client.post(f"/api/targets/{target_id}/check").status_code == 200
        events = client.get("/api/alerts").json()
        history = client.get(f"/api/targets/{target_id}/history").json()
        assert [event["kind"] for event in events] == ["recovery", "outage"]
        assert all(event["target_name"] == "Local service" for event in events)
        assert len(history) == 10
        assert history[0]["checked_at"].endswith("Z") or history[0]["checked_at"].endswith("+00:00")
        assert client.delete(f"/api/targets/{target_id}").status_code == 204
        assert client.get("/api/alerts").json() == []
        from sqlalchemy import func, select

        from netpulse.models import AlertEvent, CheckResult

        with client.app.state.session_factory() as db:
            assert db.scalar(select(func.count()).select_from(CheckResult)) == 0
            assert db.scalar(select(func.count()).select_from(AlertEvent)) == 0


def test_write_header_required_and_docs_protected():
    with make_client(auth_enabled=True, password="unique-test-password") as client:
        assert client.get("/docs").status_code == 401
        assert client.get("/openapi.json").status_code == 401
        auth = ("admin", "unique-test-password")
        assert client.get("/docs", auth=auth).status_code == 200
        assert client.get("/openapi.json", auth=auth).status_code == 200
        assert (
            client.post(
                "/api/targets/1/check", auth=auth, headers={"X-NetPulse-Request": ""}
            ).status_code
            == 403
        )
        assert client.get("/api/alerts", auth=auth).status_code == 200


def test_dashboard_has_history_and_alert_sections():
    with make_client() as client:
        response = client.get("/")
        assert response.status_code == 200
        assert 'id="history-panel"' in response.text
        assert 'id="alerts-body"' in response.text
        assert client.get("/static/app.js").status_code == 200


def test_scheduler_checks_due_targets(monkeypatch):
    import time

    async def fake_probe(*args):
        return ProbeResult("up", 2.0, "Test result")

    monkeypatch.setattr("netpulse.services.run_probe", fake_probe)
    with make_client(poller_enabled=True, poll_interval_seconds=1) as client:
        target_id = client.post(
            "/api/targets",
            json={
                "name": "Local service",
                "kind": "tcp",
                "address": "localhost",
                "port": 8000,
            },
        ).json()["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            history = client.get(f"/api/targets/{target_id}/history").json()
            if history:
                assert history[0]["status"] == "up"
                return
            time.sleep(0.1)
        raise AssertionError("Scheduler did not check a due target")
