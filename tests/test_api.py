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
    return TestClient(create_app(config))


def test_health_endpoint_is_public():
    with make_client() as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_and_list_target():
    with make_client() as client:
        created = client.post("/api/targets", json={
            "name": "Core switch",
            "kind": "tcp",
            "address": "192.168.1.2",
            "port": 22,
            "interval_seconds": 30,
        })
        assert created.status_code == 201
        assert created.json()["status"] == "unknown"
        listed = client.get("/api/targets")
    assert len(listed.json()) == 1
    assert listed.json()[0]["name"] == "Core switch"


def test_tcp_monitor_requires_port():
    with make_client() as client:
        response = client.post("/api/targets", json={
            "name": "Database", "kind": "tcp", "address": "db.internal"
        })
    assert response.status_code == 422


def test_manual_check_persists_history(monkeypatch):
    async def fake_probe(kind, address, port, timeout):
        return ProbeResult("up", 4.2, "TCP connection established")

    monkeypatch.setattr("netpulse.services.run_probe", fake_probe)
    with make_client() as client:
        created = client.post("/api/targets", json={
            "name": "Web server", "kind": "tcp", "address": "web.internal", "port": 443
        })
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
        created = client.post("/api/targets", json={
            "name": "Router", "kind": "ping", "address": "192.168.1.1"
        })
        target_id = created.json()["id"]
        deleted = client.delete(f"/api/targets/{target_id}")
        missing = client.get("/api/targets")
    assert deleted.status_code == 204
    assert missing.json() == []


def test_basic_auth_is_enforced():
    with make_client(auth_enabled=True, username="operator", password="long-test-password-123") as client:
        denied = client.get("/api/targets")
        allowed = client.get("/api/targets", auth=("operator", "long-test-password-123"))
    assert denied.status_code == 401
    assert allowed.status_code == 200
