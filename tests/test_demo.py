from fastapi.testclient import TestClient

from netpulse.main import create_demo_app


def test_demo_is_isolated_read_only(monkeypatch, tmp_path):
    real_db = tmp_path / "do-not-create" / "real.db"
    monkeypatch.setenv("NETPULSE_DATABASE_URL", f"sqlite:///{real_db}")
    monkeypatch.setenv("NETPULSE_AUTH_ENABLED", "true")
    monkeypatch.setenv("NETPULSE_WEBHOOK_URL", "https://example.test/secret")
    with TestClient(create_demo_app()) as client:
        assert client.get("/api/auth/me").json()["role"] == "viewer"
        summary = client.get("/api/summary").json()
        assert (summary["total"], summary["up"], summary["down"], summary["unknown"]) == (
            8,
            5,
            2,
            1,
        )
        targets = client.get("/api/targets").json()
        assert all(".test" in t["address"] for t in targets)
        history = client.get(f"/api/targets/{targets[0]['id']}/history").json()
        assert len(history) == 24
        assert client.get("/api/incidents").json()[1]["correlated"] is True
        assert "READ-ONLY DEMO" in client.get("/").text
        assert client.get("/login", follow_redirects=False).status_code == 303
        assert client.post("/api/targets", json={}).status_code == 405
        assert client.post(f"/api/targets/{targets[0]['id']}/check").status_code == 405
        assert client.delete(f"/api/targets/{targets[0]['id']}").status_code == 405
        assert client.post("/api/auth/login", json={}).status_code == 405
    assert not real_db.parent.exists()
