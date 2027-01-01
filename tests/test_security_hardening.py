from contextlib import ExitStack

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from test_flagship import AUTH, client

from netpulse.auth import FailureLimiter
from netpulse.config import Settings


def test_limiter_reserves_before_verification_and_bounds_global_work():
    limiter = FailureLimiter()
    with ExitStack() as active:
        for _ in range(5):
            active.enter_context(limiter.attempt("client-a"))
        with pytest.raises(HTTPException) as limited, limiter.attempt("client-a"):
            pytest.fail("A sixth concurrent verification was admitted")
        assert limited.value.status_code == 429
        for i in range(3):
            active.enter_context(limiter.attempt(f"client-b-{i}"))
        with pytest.raises(HTTPException) as limited, limiter.attempt("other-client"):
            pytest.fail("Global concurrent verification exceeded its bound")
        assert limited.value.status_code == 429
    assert limiter.active == 0
    for _ in range(5):
        with pytest.raises(HTTPException), limiter.attempt("client-a"):
            raise HTTPException(401)
    with pytest.raises(HTTPException) as limited, limiter.attempt("client-a"):
        pytest.fail("Failed verifications were incorrectly refunded")
    assert limited.value.status_code == 429
    with limiter.attempt("new-client"):
        pass


def test_bearer_tokens_cannot_create_persistent_credentials_or_manage_other_grants():
    with client(auth_enabled=True, password=AUTH[1], cookie_secure=False) as c:
        operator = c.post(
            "/api/auth/users", auth=AUTH,
            json={"username": "worker", "password": "test-worker-password", "role": "operator"},
        )
        assert operator.status_code == 201
        admin_token = c.post(
            "/api/auth/tokens", auth=AUTH, json={"label": "admin", "role": "admin"}
        ).json()
        viewer_token = c.post(
            "/api/auth/tokens", auth=AUTH, json={"label": "view", "role": "viewer"}
        ).json()

        def bearer(token):
            return {"Authorization": f"Bearer {token['token']}"}

        admin = bearer(admin_token)
        viewer = bearer(viewer_token)
        assert c.get("/api/auth/users", headers=admin).status_code == 200
        assert c.post(
            "/api/auth/users", headers=admin,
            json={"username": "new", "password": "test-another-password", "role": "admin"},
        ).status_code == 403
        assert c.patch(
            f"/api/auth/users/{operator.json()['id']}", headers=admin,
            json={"password": "test-another-password"},
        ).status_code == 403
        assert c.post(
            "/api/auth/tokens", headers=admin, json={"label": "renew"}
        ).status_code == 403
        assert [x["id"] for x in c.get("/api/auth/tokens", headers=viewer).json()] == [
            viewer_token["id"]
        ]
        assert c.delete(
            f"/api/auth/tokens/{admin_token['id']}", headers=viewer
        ).status_code == 404
        assert c.get("/api/auth/me", headers=admin).status_code == 200
        assert c.delete(
            f"/api/auth/tokens/{viewer_token['id']}", headers=viewer
        ).status_code == 204
        assert c.get("/api/auth/me", headers=viewer).status_code == 401
        assert c.patch(
            f"/api/auth/users/{operator.json()['id']}", auth=AUTH, json={"password": ""}
        ).status_code == 422
        assert c.patch(
            f"/api/auth/users/{operator.json()['id']}", auth=AUTH, json={"enabled": False}
        ).status_code == 200
        assert c.get(
            "/api/targets", auth=("worker", "test-worker-password")
        ).status_code == 401


def test_scope_configuration_rejects_empty_entries_and_bootstrap_limits():
    for value in (" ", ",", "127.0.0.0/8,", ",127.0.0.0/8"):
        with pytest.raises(ValidationError):
            Settings(allowed_cidrs=value)
    assert Settings(allowed_cidrs=" 127.0.0.0/8 , ::1/128 ").allowed_cidrs == (
        "127.0.0.0/8,::1/128"
    )
    with pytest.raises(ValidationError):
        Settings(auth_enabled=True, password="a" * 1025)
    with pytest.raises(ValidationError):
        Settings(username="a" * 81)


def test_authenticated_api_and_dashboard_never_cached():
    with client(auth_enabled=True, password=AUTH[1]) as c:
        for path in ("/", "/api/targets", "/api/summary", "/openapi.json", "/docs"):
            response = c.get(path, auth=AUTH)
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
        assert c.get("/api/targets").headers["Cache-Control"] == "no-store"


def test_invalid_configuration_does_not_log_secret_values():
    with pytest.raises(ValidationError) as error:
        Settings(
            auth_enabled=True,
            password="synthetic-secret-never-log",
            allowed_cidrs="invalid-network",
        )
    assert "synthetic-secret-never-log" not in str(error.value)
