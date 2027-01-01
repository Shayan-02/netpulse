"""Role-based access, hashed passwords and expiring opaque credentials."""

import hashlib
import secrets
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select, update

from . import mfa
from .models import AuditEvent, AuthGrant, AuthUser, RecoveryCode

HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
SECURITY = HTTPBasic(auto_error=False)
ROLE_ORDER = {"viewer": 0, "operator": 1, "admin": 2}
COOKIE = "netpulse_session"
Role = Literal["viewer", "operator", "admin"]
router = APIRouter(prefix="/api/auth", tags=["authentication"])


@dataclass(frozen=True)
class Principal:
    username: str
    role: str
    user_id: int | None
    grant_id: int | None = None
    auth_version: int = 0
    credential_kind: str = "password"


class FailureLimiter:
    """Reserve verification slots atomically; retain only failed attempts."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}
        self.active = 0

    @contextmanager
    def attempt(self, key):
        with self.lock:
            now = time.monotonic()
            self.entries = {k: v for k, v in self.entries.items() if v[0] > now}
            until, count = self.entries.get(key, (now + 60, 0))
            if count >= 5:
                raise HTTPException(429, "Too many failed attempts", headers={"Retry-After": "60"})
            if self.active >= 8 or (key not in self.entries and len(self.entries) >= 4096):
                raise HTTPException(
                    429, "Authentication temporarily limited", headers={"Retry-After": "5"}
                )
            self.entries[key] = (until, count + 1)
            self.active += 1
        failed = False
        try:
            yield
        except HTTPException as exc:
            failed = exc.status_code == 401
            raise
        finally:
            with self.lock:
                self.active -= 1
                current = self.entries.get(key)
                if not failed and current and current[0] == until:
                    if current[1] == 1:
                        del self.entries[key]
                    else:
                        self.entries[key] = (until, current[1] - 1)


def bootstrap(factory, settings):
    if not settings.auth_enabled:
        return
    with factory() as db:
        if db.scalar(select(AuthUser.id).limit(1)) is None:
            encoded = settings.password_hash or HASHER.hash(settings.password)
            # Reject an invalid encoded credential at first startup.
            HASHER.check_needs_rehash(encoded)
            db.add(AuthUser(username=settings.username, password_hash=encoded, role="admin"))
            db.commit()


def now_utc(value=None):
    if value is None:
        return datetime.now(UTC)
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def audit(db, actor, action, subject):
    db.add(AuditEvent(actor=actor[:80], action=action[:80], subject=str(subject)[:80]))


def unauthorized():
    return HTTPException(
        401, "Authentication required or invalid credentials", headers={"WWW-Authenticate": "Basic"}
    )


def request_key(request):
    return request.client.host if request.client else "unknown"


def verify_password(request, db, username, password):
    if len(username) > 80 or len(password) > 1024:
        raise unauthorized()
    user = db.scalar(select(AuthUser).where(AuthUser.username == username))
    encoded = user.password_hash if user is not None else request.app.state.dummy_hash
    try:
        valid = HASHER.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        valid = False
    if not valid or user is None or not user.enabled:
        raise unauthorized()
    return user


def authentication_attempt(request):
    return request.app.state.auth_limiter.attempt(request_key(request))


def authenticate_password(request, username, password):
    with authentication_attempt(request), request.app.state.session_factory() as db:
        user = verify_password(request, db, username, password)
        if user.mfa_secret:
            raise unauthorized()
        return Principal(user.username, user.role, user.id, auth_version=user.auth_version)


def require_auth(
    request: Request, credentials: Annotated[HTTPBasicCredentials | None, Depends(SECURITY)]
) -> Principal:
    if not request.app.state.settings.auth_enabled:
        return Principal("local-development", "admin", None)
    if credentials is not None:
        return authenticate_password(request, credentials.username, credentials.password)
    auth = request.headers.get("Authorization", "")
    kind = "api" if auth.lower().startswith("bearer ") else "session"
    raw = auth[7:].strip() if kind == "api" else request.cookies.get(COOKIE, "")
    if not raw or len(raw) > 256:
        raise unauthorized()
    with request.app.state.session_factory() as db:
        grant = db.scalar(
            select(AuthGrant).where(AuthGrant.digest == digest(raw), AuthGrant.kind == kind)
        )
        if grant is not None and now_utc(grant.expires_at) > now_utc():
            user = db.get(AuthUser, grant.user_id)
            if user and user.enabled:
                role = min((user.role, grant.role), key=ROLE_ORDER.__getitem__)
                return Principal(user.username, role, user.id, grant.id, user.auth_version, kind)
    raise unauthorized()


def require_operator(principal: Annotated[Principal, Depends(require_auth)]):
    if ROLE_ORDER[principal.role] < ROLE_ORDER["operator"]:
        raise HTTPException(403, "Operator role required")
    return principal


def require_admin(principal: Annotated[Principal, Depends(require_auth)]):
    if principal.role != "admin" or principal.user_id is None:
        raise HTTPException(403, "Authenticated administrator required")
    return principal


def require_interactive_admin(principal: Annotated[Principal, Depends(require_admin)]):
    # Expiring API credentials cannot create permanent account credentials.
    if principal.credential_kind == "api":
        raise HTTPException(403, "Use a browser session or password authentication")
    return principal


def require_write_header(x_netpulse_request: Annotated[str | None, Header()] = None):
    if x_netpulse_request != "1":
        raise HTTPException(403, "Set X-NetPulse-Request: 1 for writes")


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: SecretStr
    code: SecretStr = SecretStr("")


class UserCreate(Login):
    role: Role = "viewer"


class UserUpdate(BaseModel):
    password: SecretStr | None = None
    role: Role | None = None
    enabled: bool | None = None


class TokenCreate(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    role: Role = "viewer"
    ttl_seconds: int = Field(default=86400, ge=60, le=90 * 86400)


def new_grant(db, principal, kind, label, role, ttl):
    # Serialize issuance against password/role/MFA changes and reject stale principals.
    result = db.execute(
        update(AuthUser)
        .where(
            AuthUser.id == principal.user_id,
            AuthUser.auth_version == principal.auth_version,
            AuthUser.enabled.is_(True),
        )
        .values(auth_version=AuthUser.auth_version)
    )
    if result.rowcount != 1:
        raise unauthorized()
    raw = secrets.token_urlsafe(32)
    grant = AuthGrant(
        digest=digest(raw),
        user_id=principal.user_id,
        kind=kind,
        label=label,
        role=role,
        expires_at=now_utc() + timedelta(seconds=ttl),
    )
    db.add(grant)
    db.flush()
    return raw, grant


@router.post("/login", dependencies=[Depends(require_write_header)])
def login(payload: Login, request: Request, response: Response):
    settings = request.app.state.settings
    if not settings.auth_enabled:
        raise HTTPException(403, "Authentication is disabled")
    with authentication_attempt(request), request.app.state.session_factory() as db:
        user = verify_password(request, db, payload.username, payload.password.get_secret_value())
        code = payload.code.get_secret_value()
        if user.mfa_secret and (
            len(code) > 128 or not mfa.consume_factor(db, settings, user, code)
        ):
            raise unauthorized()
        principal = Principal(user.username, user.role, user.id, auth_version=user.auth_version)
        db.execute(delete(AuthGrant).where(AuthGrant.expires_at <= now_utc()))
        old = request.cookies.get(COOKIE)
        if old:
            db.execute(
                delete(AuthGrant).where(
                    AuthGrant.digest == digest(old), AuthGrant.kind == "session"
                )
            )
        raw, _ = new_grant(
            db, principal, "session", "browser", principal.role, settings.session_ttl_seconds
        )
        audit(db, principal.username, "login", principal.username)
        db.commit()
    response.set_cookie(
        COOKIE,
        raw,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"username": principal.username, "role": principal.role}


@router.post("/logout", dependencies=[Depends(require_write_header)])
def logout(
    request: Request, response: Response, principal: Annotated[Principal, Depends(require_auth)]
):
    raw = request.cookies.get(COOKIE)
    if raw:
        with request.app.state.session_factory() as db:
            db.execute(
                delete(AuthGrant).where(
                    AuthGrant.digest == digest(raw), AuthGrant.kind == "session"
                )
            )
            audit(db, principal.username, "logout", principal.username)
            db.commit()
    response.delete_cookie(
        COOKIE,
        path="/",
        secure=request.app.state.settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return {"ok": True}


@router.get("/me")
def me(principal: Annotated[Principal, Depends(require_auth)]):
    return {"username": principal.username, "role": principal.role}


def validate_new_password(value):
    if not 16 <= len(value) <= 1024:
        raise HTTPException(422, "Password must contain 16–1024 characters")


@router.get("/users")
def list_users(request: Request, _admin: Annotated[Principal, Depends(require_admin)]):
    with request.app.state.session_factory() as db:
        return [
            {"id": u.id, "username": u.username, "role": u.role, "enabled": u.enabled}
            for u in db.scalars(select(AuthUser).order_by(AuthUser.username))
        ]


@router.post("/users", status_code=201, dependencies=[Depends(require_write_header)])
def create_user(
    payload: UserCreate,
    request: Request,
    admin: Annotated[Principal, Depends(require_interactive_admin)],
):
    password = payload.password.get_secret_value()
    validate_new_password(password)
    if (
        not payload.username.strip()
        or not all(32 <= ord(char) < 127 for char in payload.username)
        or ":" in payload.username
    ):
        raise HTTPException(422, "Invalid username")
    with request.app.state.session_factory() as db:
        if db.scalar(select(AuthUser.id).where(AuthUser.username == payload.username)):
            raise HTTPException(409, "Username already exists")
        user = AuthUser(
            username=payload.username, password_hash=HASHER.hash(password), role=payload.role
        )
        db.add(user)
        audit(db, admin.username, "user.create", payload.username)
        db.commit()
        return {"id": user.id, "username": user.username, "role": user.role}


@router.patch("/users/{uid}", dependencies=[Depends(require_write_header)])
def update_user(
    uid: int,
    payload: UserUpdate,
    request: Request,
    admin: Annotated[Principal, Depends(require_interactive_admin)],
):
    with request.app.state.session_factory() as db:
        user = db.get(AuthUser, uid)
        if not user:
            raise HTTPException(404, "User not found")
        if uid == admin.user_id and (
            payload.enabled is False or payload.role not in (None, "admin")
        ):
            raise HTTPException(409, "Cannot disable or demote yourself")
        changes = {
            "auth_version": AuthUser.auth_version + 1,
            "mfa_pending": None,
        }
        if payload.password is not None:
            password = payload.password.get_secret_value()
            validate_new_password(password)
            changes["password_hash"] = HASHER.hash(password)
        if payload.enabled is not None:
            changes["enabled"] = payload.enabled
        if payload.role is not None:
            changes["role"] = payload.role
        result = db.execute(
            update(AuthUser)
            .where(AuthUser.id == uid, AuthUser.auth_version == user.auth_version)
            .values(**changes)
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Account changed; retry")
        db.execute(delete(AuthGrant).where(AuthGrant.user_id == uid))
        audit(db, admin.username, "user.update", user.username)
        db.commit()
        return {
            "id": user.id,
            "username": user.username,
            "role": user.role,
            "enabled": user.enabled,
        }


@router.get("/tokens")
def list_tokens(request: Request, principal: Annotated[Principal, Depends(require_auth)]):
    if principal.user_id is None:
        raise HTTPException(403, "Authentication required")
    with request.app.state.session_factory() as db:
        query = select(AuthGrant).where(
            AuthGrant.user_id == principal.user_id, AuthGrant.kind == "api"
        )
        if principal.credential_kind == "api":
            query = query.where(AuthGrant.id == principal.grant_id)
        grants = db.scalars(query).all()
        return [
            {"id": g.id, "label": g.label, "role": g.role, "expires_at": now_utc(g.expires_at)}
            for g in grants
        ]


@router.post("/tokens", status_code=201, dependencies=[Depends(require_write_header)])
def create_token(
    payload: TokenCreate,
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(require_auth)],
):
    if principal.user_id is None or ROLE_ORDER[payload.role] > ROLE_ORDER[principal.role]:
        raise HTTPException(403, "Cannot grant a greater role")
    # Bearer credentials cannot mint fresh credentials (prevents unbounded renewal).
    if principal.credential_kind == "api":
        raise HTTPException(403, "Use a browser session or password authentication")
    with request.app.state.session_factory() as db:
        raw, grant = new_grant(
            db, principal, "api", payload.label, payload.role, payload.ttl_seconds
        )
        audit(db, principal.username, "token.create", grant.id)
        db.commit()
        response.headers["Cache-Control"] = "no-store"
        return {"id": grant.id, "token": raw, "expires_at": now_utc(grant.expires_at)}


@router.delete("/tokens/{tid}", status_code=204, dependencies=[Depends(require_write_header)])
def revoke_token(
    tid: int, request: Request, principal: Annotated[Principal, Depends(require_auth)]
):
    with request.app.state.session_factory() as db:
        grant = db.get(AuthGrant, tid)
        if (
            grant is None
            or grant.user_id != principal.user_id
            or grant.kind != "api"
            or (principal.credential_kind == "api" and grant.id != principal.grant_id)
        ):
            raise HTTPException(404, "Token not found")
        db.delete(grant)
        audit(db, principal.username, "token.revoke", tid)
        db.commit()
    return Response(status_code=204)


@router.get("/audit")
def audit_events(request: Request, _admin: Annotated[Principal, Depends(require_admin)]):
    with request.app.state.session_factory() as db:
        return [
            {
                "actor": e.actor,
                "action": e.action,
                "subject": e.subject,
                "created_at": now_utc(e.created_at),
            }
            for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(200))
        ]


class MFAChange(BaseModel):
    password: SecretStr
    code: SecretStr = SecretStr("")


def mfa_user(request, db, principal, payload):
    if principal.user_id is None or principal.credential_kind == "api":
        raise HTTPException(403, "Use a browser session or password authentication")
    user = verify_password(request, db, principal.username, payload.password.get_secret_value())
    if user.auth_version != principal.auth_version:
        raise unauthorized()
    return user


@router.get("/mfa")
def mfa_status(request: Request, principal: Annotated[Principal, Depends(require_auth)]):
    with request.app.state.session_factory() as db:
        user = db.get(AuthUser, principal.user_id) if principal.user_id else None
        return {
            "available": bool(request.app.state.settings.mfa_key and user),
            "enabled": bool(user and user.mfa_secret),
        }


@router.post("/mfa/enroll", dependencies=[Depends(require_write_header)])
def mfa_enroll(
    request: Request,
    response: Response,
    payload: MFAChange,
    principal: Annotated[Principal, Depends(require_auth)],
):
    settings = request.app.state.settings
    with authentication_attempt(request), request.app.state.session_factory() as db:
        user = mfa_user(request, db, principal, payload)
        if user.mfa_secret:
            raise HTTPException(409, "MFA already enabled")
        secret = pyotp.random_base32()
        pending = mfa.seal(settings, user.id, secret)
        result = db.execute(
            update(AuthUser)
            .where(
                AuthUser.id == user.id,
                AuthUser.auth_version == user.auth_version,
                AuthUser.mfa_secret.is_(None),
            )
            .values(mfa_pending=pending)
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Account changed; retry")
        db.commit()
        response.headers["Cache-Control"] = "no-store"
        return {
            "secret": secret,
            "uri": pyotp.TOTP(secret).provisioning_uri(
                name=principal.username, issuer_name="NetPulse"
            ),
        }


def finish_mfa(db, user, principal, action):
    db.execute(delete(AuthGrant).where(AuthGrant.user_id == user.id))
    audit(db, principal.username, action, principal.username)


@router.post("/mfa/confirm", dependencies=[Depends(require_write_header)])
def mfa_confirm(
    request: Request,
    response: Response,
    payload: MFAChange,
    principal: Annotated[Principal, Depends(require_auth)],
):
    settings = request.app.state.settings
    with authentication_attempt(request), request.app.state.session_factory() as db:
        user = mfa_user(request, db, principal, payload)
        if user.mfa_secret or not user.mfa_pending:
            raise HTTPException(409, "Start MFA enrollment first")
        secret = mfa.user_secret(settings, user.id, user.mfa_pending, pending=True)
        counter = mfa.match_counter(secret, payload.code.get_secret_value())
        if counter is None:
            raise unauthorized()
        result = db.execute(
            update(AuthUser)
            .where(
                AuthUser.id == user.id,
                AuthUser.auth_version == user.auth_version,
                AuthUser.mfa_pending == user.mfa_pending,
                AuthUser.mfa_secret.is_(None),
            )
            .values(
                mfa_secret=user.mfa_pending,
                mfa_pending=None,
                mfa_counter=counter,
                auth_version=AuthUser.auth_version + 1,
            )
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Enrollment changed; retry")
        codes = mfa.recovery_codes(db, user.id)
        finish_mfa(db, user, principal, "mfa.enable")
        db.commit()
        response.headers["Cache-Control"] = "no-store"
        return {"recovery_codes": codes, "reauthenticate": True}


@router.post("/mfa/disable", dependencies=[Depends(require_write_header)])
def mfa_disable(
    request: Request,
    payload: MFAChange,
    principal: Annotated[Principal, Depends(require_auth)],
):
    with authentication_attempt(request), request.app.state.session_factory() as db:
        user = mfa_user(request, db, principal, payload)
        code = payload.code.get_secret_value()
        if not user.mfa_secret:
            raise HTTPException(409, "MFA not enabled")
        if len(code) > 128 or not mfa.consume_factor(db, request.app.state.settings, user, code):
            raise unauthorized()
        result = db.execute(
            update(AuthUser)
            .where(
                AuthUser.id == user.id,
                AuthUser.auth_version == user.auth_version,
            )
            .values(
                mfa_secret=None,
                mfa_pending=None,
                mfa_counter=-1,
                auth_version=AuthUser.auth_version + 1,
            )
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Account changed; retry")
        db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
        finish_mfa(db, user, principal, "mfa.disable")
        db.commit()
        return {"reauthenticate": True}
