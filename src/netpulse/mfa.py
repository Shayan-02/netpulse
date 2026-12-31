"""Encrypted TOTP enrollment and atomic one-time credential consumption."""

import hashlib
import hmac
import secrets
import time

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import delete, update

from .models import AuthUser, RecoveryCode


def cipher(settings):
    if not settings.mfa_key:
        raise HTTPException(503, "MFA key is not configured; contact the administrator")
    return Fernet(settings.mfa_key.encode())


def unseal(settings, value, *, pending=False):
    try:
        return cipher(settings).decrypt(value.encode(), ttl=600 if pending else None).decode()
    except (InvalidToken, ValueError, UnicodeError) as exc:
        if pending:
            raise HTTPException(409, "Enrollment expired or invalid; start setup again") from exc
        raise HTTPException(503, "MFA key cannot decrypt credentials") from exc


def seal(settings, user_id, secret):
    return cipher(settings).encrypt(f"{user_id}:{secret}".encode()).decode()


def user_secret(settings, user_id, value, *, pending=False):
    owner, _, secret = unseal(settings, value, pending=pending).partition(":")
    if owner != str(user_id) or not secret:
        raise HTTPException(503, "MFA credential cannot be read")
    return secret


def match_counter(secret, code):
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    current = int(time.time()) // 30
    totp = pyotp.TOTP(secret)
    for counter in (current, current - 1, current + 1):
        if hmac.compare_digest(totp.at(counter * 30), code):
            return counter
    return None


def code_digest(code):
    return hashlib.sha256(code.strip().lower().encode()).hexdigest()


def consume_factor(db, settings, user, code):
    # Missing/malformed key must fail closed even if recovery codes exist.
    secret = user_secret(settings, user.id, user.mfa_secret)
    counter = match_counter(secret, code)
    if counter is not None:
        result = db.execute(
            update(AuthUser)
            .where(
                AuthUser.id == user.id,
                AuthUser.auth_version == user.auth_version,
                AuthUser.mfa_counter < counter,
            )
            .values(mfa_counter=counter)
        )
        return result.rowcount == 1
    result = db.execute(
        delete(RecoveryCode).where(
            RecoveryCode.user_id == user.id, RecoveryCode.digest == code_digest(code)
        )
    )
    return result.rowcount == 1


def recovery_codes(db, user_id):
    codes = [secrets.token_hex(16) for _ in range(8)]
    db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    db.add_all(RecoveryCode(user_id=user_id, digest=code_digest(code)) for code in codes)
    return codes
