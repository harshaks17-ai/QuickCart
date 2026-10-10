"""Phone OTP and Google/Apple sign-in.

Nothing here fakes an identity. If a provider is not configured the endpoint says so
instead of letting anyone in.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, Conflict, NotFound, Unauthorized
from app.core.security import utcnow
from app.models.enums import UserRole
from app.models.user import OAuthIdentity, OtpRequest, User

log = logging.getLogger("scan2go.auth")

OTP_TTL_MINUTES = 6
OTP_MAX_ATTEMPTS = 5
GOOGLE_JWKS = "https://www.googleapis.com/oauth2/v3/certs"
APPLE_JWKS = "https://appleid.apple.com/auth/keys"
GOOGLE_ISSUER = ("https://accounts.google.com", "accounts.google.com")


class ProviderNotConfigured(AppError):
    status_code = 501
    code = "provider_not_configured"
    message = "This sign-in method is not configured on the server."


def hash_otp(code: str, phone: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


def request_otp(db: Session, phone: str, purpose: str = "login") -> dict:
    """Issue a 6 digit OTP. In development the code is returned so it can be tested."""
    recent = db.scalars(
        select(OtpRequest).where(
            OtpRequest.phone == phone,
            OtpRequest.purpose == purpose,
            OtpRequest.consumed_at.is_(None),
        )
    ).all()
    for row in recent:
        if row.expires_at > utcnow() and row.created_at > utcnow() - timedelta(seconds=45):
            raise Conflict("Please wait before asking for another code.", code="otp_throttled")

    code = f"{secrets.randbelow(1000000):06d}"
    db.add(
        OtpRequest(
            phone=phone,
            code_hash=hash_otp(code, phone),
            purpose=purpose,
            expires_at=utcnow() + timedelta(minutes=OTP_TTL_MINUTES),
        )
    )
    db.commit()
    dev_code = code if settings.environment != "production" else None
    log.info("otp issued for %s (%s)", phone, "dev" if dev_code else "production")
    return {
        "sent": True,
        "expires_in": OTP_TTL_MINUTES * 60,
        "phone_masked": f"{phone[:2]}*******{phone[-2:]}",
        "dev_code": dev_code,
    }


def verify_otp(db: Session, phone: str, code: str, purpose: str = "login") -> User:
    rows = db.scalars(
        select(OtpRequest)
        .where(OtpRequest.phone == phone, OtpRequest.purpose == purpose, OtpRequest.consumed_at.is_(None))
        .order_by(OtpRequest.created_at.desc())
    ).all()
    for row in rows:
        if row.expires_at < utcnow():
            continue
        if hmac.compare_digest(row.code_hash, hash_otp(code, phone)):
            row.consumed_at = utcnow()
            db.flush()
            return _customer_for_phone(db, phone)
        row.attempts += 1
        if row.attempts >= OTP_MAX_ATTEMPTS:
            row.consumed_at = utcnow()
    db.commit()
    raise Unauthorized("That code is wrong or has expired.", code="otp_invalid")


def _customer_for_phone(db: Session, phone: str) -> User:
    user = db.scalars(select(User).where(User.phone == phone)).first()
    if user is not None:
        if not user.is_active:
            raise Unauthorized("This account has been deactivated.", code="account_disabled")
        return user
    user = User(
        role=UserRole.CUSTOMER,
        phone=phone,
        full_name="Scan2Go Customer",
        password_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        user = db.scalars(select(User).where(User.phone == phone)).first()
        if user is None:
            raise Conflict("Could not create the account. Try again.", code="account_create_failed")
    return user


# --------------------------------------------------------------------- OAuth
def provider_status() -> dict:
    return {
        "phone": True,
        "google": bool(settings.google_client_id),
        "apple": bool(settings.apple_client_id),
    }


def _google_keys() -> dict:
    try:
        with urllib.request.urlopen(GOOGLE_JWKS, timeout=10) as resp:
            import json

            return json.loads(resp.read())
    except Exception:  # pragma: no cover - network failure
        log.exception("could not fetch google jwks")
        raise Unauthorized("Google sign-in is unavailable right now.", code="provider_unreachable")


def _verify_google(id_token: str) -> dict:
    if not settings.google_client_id:
        raise ProviderNotConfigured("Google sign-in is not configured on this server.")
    jwks = _google_keys()
    header = jwt.get_unverified_header(id_token)
    key = next((k for k in jwks["keys"] if k.get("kid") == header.get("kid")), None)
    if key is None:
        raise Unauthorized("Google token is not recognised.", code="oauth_invalid")
    from jwt.algorithms import RSAAlgorithm

    public_key = RSAAlgorithm.from_jwk(key)
    claims = jwt.decode(
        id_token,
        public_key,
        algorithms=["RS256"],
        audience=settings.google_client_id,
        issuer=GOOGLE_ISSUER,
    )
    if not claims.get("email_verified") and claims.get("email") is None:
        raise Unauthorized("Google account has no usable email.", code="oauth_invalid")
    return {
        "subject": claims["sub"],
        "email": (claims.get("email") or "").lower() or None,
        "name": claims.get("name"),
    }


def _verify_apple(id_token: str) -> dict:
    if not settings.apple_client_id:
        raise ProviderNotConfigured("Apple sign-in is not configured on this server.")
    from jwt.algorithms import RSAAlgorithm

    jwks_client = jwt.PyJWKClient(APPLE_JWKS)
    signing_key = jwks_client.get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        signing_key.key,
        algorithms=["RS256"],
        audience=settings.apple_client_id,
        issuer="https://appleid.apple.com",
    )
    email = claims.get("email")
    return {
        "subject": claims["sub"],
        "email": (email or "").lower() or None,
        "name": None,
    }


def login_with_provider(db: Session, provider: str, id_token: str) -> User:
    provider = provider.lower()
    if provider == "google":
        claims = _verify_google(id_token)
    elif provider == "apple":
        claims = _verify_apple(id_token)
    else:
        raise NotFound("Unknown sign-in provider.", code="provider_unknown")

    identity = db.scalars(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == provider, OAuthIdentity.subject == claims["subject"]
        )
    ).first()
    if identity is not None:
        user = db.get(User, identity.user_id)
        if user is None or not user.is_active:
            raise Unauthorized("This account has been deactivated.", code="account_disabled")
        identity.email = claims.get("email") or identity.email
        identity.display_name = claims.get("name") or identity.display_name
        db.flush()
        return user

    email = claims.get("email")
    user = db.scalars(select(User).where(User.email == email)).first() if email else None
    if user is None:
        user = User(
            role=UserRole.CUSTOMER,
            email=email,
            phone=None,
            full_name=claims.get("name") or (email.split("@")[0] if email else "Scan2Go Customer"),
            password_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
            is_active=True,
        )
        db.add(user)
        db.flush()
    elif not user.is_active:
        raise Unauthorized("This account has been deactivated.", code="account_disabled")

    db.add(
        OAuthIdentity(
            provider=provider,
            subject=claims["subject"],
            user_id=user.id,
            email=email,
            display_name=claims.get("name"),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        identity = db.scalars(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == provider, OAuthIdentity.subject == claims["subject"]
            )
        ).first()
        user = db.get(User, identity.user_id) if identity else None
        if user is None:
            raise Conflict("Could not link this account. Try again.", code="link_failed")
    return user


def apple_authorize_url(redirect_uri: str, state: str) -> str:
    if not settings.apple_client_id:
        raise ProviderNotConfigured("Apple sign-in is not configured on this server.")
    query = urllib.parse.urlencode(
        {
            "client_id": settings.apple_client_id,
            "response_type": "code id_token",
            "scope": "name email",
            "redirect_uri": redirect_uri,
            "state": state,
            "response_mode": "form_post",
        }
    )
    return f"https://appleid.apple.com/auth/authorize?{query}"


def exchange_apple_code(code: str, redirect_uri: str) -> str:
    """Trade an Apple authorization code for an identity token."""
    if not settings.apple_client_id:
        raise ProviderNotConfigured("Apple sign-in is not configured on this server.")
    payload = urllib.parse.urlencode(
        {
            "client_id": settings.apple_client_id,
            "client_secret": settings.apple_client_secret or "",
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
    ).encode()
    request = urllib.request.Request(
        "https://appleid.apple.com/auth/token",
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            import json

            return json.loads(resp.read())["id_token"]
    except urllib.error.HTTPError as exc:  # pragma: no cover - upstream failure
        log.warning("apple token exchange failed: %s", exc.code)
        raise Unauthorized("Apple sign-in failed. Please try again.", code="oauth_exchange_failed")