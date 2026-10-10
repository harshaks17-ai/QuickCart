from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.errors import Unauthorized

_hasher = PasswordHasher(time_cost=2, memory_cost=64 * 1024, parallelism=2)

TokenType = Literal["access", "refresh", "exit"]


# ---------------------------------------------------------------- passwords
def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        _hasher.verify(hashed, plain)
        return True
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except Exception:
        return False


# ---------------------------------------------------------------- tokens
def utcnow() -> datetime:
    """Naive UTC - every datetime column in this app stores naive UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_jti() -> str:
    return uuid.uuid4().hex


def random_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64u_decode(raw: str) -> bytes:
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def _epoch(value: datetime) -> int:
    """Naive UTC datetime -> correct POSIX epoch (immune to server timezone)."""
    return int(value.replace(tzinfo=timezone.utc).timestamp())


epoch = _epoch


def create_access_token(*, subject: str, role: str, extra: dict[str, Any] | None = None) -> tuple[str, datetime, str]:
    jti = new_jti()
    now = utcnow()
    exp = now + timedelta(minutes=settings.access_token_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "typ": "access",
        "jti": jti,
        "iat": _epoch(now),
        "exp": _epoch(exp),
    }
    if extra:
        payload.update(extra)
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, exp, jti


def create_refresh_token(*, subject: str) -> tuple[str, datetime, str]:
    jti = new_jti()
    now = utcnow()
    exp = now + timedelta(days=settings.refresh_token_days)
    token = jwt.encode(
        {
            "sub": subject,
            "typ": "refresh",
            "jti": jti,
            "iat": _epoch(now),
            "exp": _epoch(exp),
        },
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, exp, jti


def decode_token(token: str, expected_type: TokenType) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Session expired. Please sign in again.", code="token_expired")
    except jwt.InvalidTokenError:
        raise Unauthorized("Invalid token.", code="token_invalid")
    if payload.get("typ") != expected_type:
        raise Unauthorized("Invalid token.", code="token_invalid")
    return payload


# ------------------------------------------- signed single-use exit tokens
def sign_exit_payload(payload: dict[str, Any]) -> str:
    """Compact detached-signature format: <b64url(payload)>.<b64url(hmac)>."""
    body = _b64u(json_bytes(payload))
    sig = _b64u(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_exit_payload(token: str) -> dict[str, Any]:
    import json

    try:
        body, sig = token.split(".", 1)
    except ValueError:
        raise Unauthorized("Invalid exit code.", code="exit_token_invalid")
    expected = _b64u(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise Unauthorized("Invalid exit code.", code="exit_token_invalid")
    try:
        return json.loads(_b64u_decode(body))
    except Exception:
        raise Unauthorized("Invalid exit code.", code="exit_token_invalid")


def json_bytes(obj: Any) -> bytes:
    import json

    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()