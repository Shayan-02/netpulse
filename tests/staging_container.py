"""Exercise the actual isolated release container via HTTP; never contacts external hosts."""

import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

import pyotp

BASE = "http://127.0.0.1:8080"
ADMIN = os.environ.get("NETPULSE_USERNAME", "admin")
PASSWORD = os.environ["NETPULSE_PASSWORD"]
OPERATOR_PASSWORD = "staging-only-operator-password"
VIEWER_PASSWORD = "staging-only-viewer-password"


def browser():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    )


def request(opener, path, status=200, *, method="GET", data=None, token=None):
    headers = {"X-NetPulse-Request": "1"}
    if data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        response = opener.open(req, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.status == status, (path, response.status, status)
        body = response.read()
        if response.headers.get("Content-Type", "").startswith("application/json") and body:
            body = json.loads(body)
        return body, response.headers


def login(opener, username, password, code="", status=200):
    return request(
        opener, "/api/auth/login", status,
        method="POST", data={"username": username, "password": password, "code": code},
    )


def initial():
    admin, viewer, operator, anonymous = (browser() for _ in range(4))
    request(anonymous, "/api/targets", 401)
    _, headers = login(admin, ADMIN, PASSWORD)
    assert "HttpOnly" in headers["Set-Cookie"] and "SameSite=strict" in headers["Set-Cookie"]
    summary, headers = request(admin, "/api/summary")
    assert summary["total"] == 0 and headers["Cache-Control"] == "no-store"
    request(admin, "/")
    request(admin, "/static/app.js")
    for username, password, role in (
        ("viewer", VIEWER_PASSWORD, "viewer"),
        ("operator", OPERATOR_PASSWORD, "operator"),
    ):
        request(
            admin, "/api/auth/users", 201, method="POST",
            data={"username": username, "password": password, "role": role},
        )
    login(viewer, "viewer", VIEWER_PASSWORD)
    login(operator, "operator", OPERATOR_PASSWORD)
    payload = {"name": "Local synthetic health", "kind": "http", "address": BASE + "/healthz"}
    request(viewer, "/api/targets", 403, method="POST", data=payload)
    target, _ = request(operator, "/api/targets", 201, method="POST", data=payload)
    checked, _ = request(operator, f"/api/targets/{target['id']}/check", method="POST")
    assert checked["status"] == "up"
    denied, _ = request(
        operator, "/api/targets", 201, method="POST",
        data={"name": "Synthetic outside scope", "kind": "tcp", "address": "192.0.2.1",
              "port": 80},
    )
    checked, _ = request(operator, f"/api/targets/{denied['id']}/check", method="POST")
    assert checked["status"] == "unknown"
    assert checked["last_message"] == "Destination outside authorized network scope"
    grant, _ = request(
        admin, "/api/auth/tokens", 201, method="POST", data={"label": "staging", "role": "admin"}
    )
    token = grant["token"]
    request(anonymous, "/api/auth/users", token=token)
    request(
        anonymous, "/api/auth/users", 403, method="POST", token=token,
        data={"username": "denied", "password": "staging-only-denied-password", "role": "admin"},
    )
    setup, _ = request(admin, "/api/auth/mfa/enroll", method="POST", data={"password": PASSWORD})
    code = pyotp.TOTP(setup["secret"]).now()
    confirmed, _ = request(
        admin, "/api/auth/mfa/confirm", method="POST", data={"password": PASSWORD, "code": code}
    )
    assert len(confirmed["recovery_codes"]) == 8
    request(anonymous, "/api/auth/me", 401, token=token)
    request(admin, "/api/auth/me", 401)
    recovery = confirmed["recovery_codes"][0]
    login(admin, ADMIN, PASSWORD, recovery)
    request(admin, "/api/auth/logout", method="POST")
    login(admin, ADMIN, PASSWORD, recovery, status=401)
    print("Authenticated staging: RBAC, scoped probe, token invalidation, MFA and recovery passed")


def restarted():
    operator = browser()
    login(operator, "operator", OPERATOR_PASSWORD)
    targets, _ = request(operator, "/api/targets")
    by_name = {target["name"]: target for target in targets}
    target = by_name["Local synthetic health"]
    history, _ = request(operator, f"/api/targets/{target['id']}/history")
    assert target["status"] == "up" and history[0]["status"] == "up"
    assert by_name["Synthetic outside scope"]["status"] == "unknown"
    login(browser(), ADMIN, PASSWORD, status=401)
    print("Restart staging: accounts, MFA requirement, monitor records and history persisted")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "restart":
        restarted()
    else:
        initial()
