from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession, client_ip
from app.core.errors import Unauthorized
from app.core.ratelimit import FailGuard, RateLimiter
from app.models.order import AuditLog
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    ProviderTokenIn,
    RefreshRequest,
    SignupRequest,
    TokenResponse,
    UserOut,
)
from app.services import auth as auth_service
from app.services import identity as identity_service

router = APIRouter(prefix="/api/auth", tags=["auth"])

_limiter = RateLimiter(settings.rate_limit_auth_per_minute, 60)
_otp_limiter = RateLimiter(5, 300)
# password guessing is per-account, not per-ip: lock the identifier itself
_login_guard = FailGuard(settings.login_lockout_attempts, settings.login_lockout_window_seconds)
_otp_guard = FailGuard(8, 900)


def _audit(db, request: Request, action: str, actor_id, target, detail=None) -> None:
    from datetime import datetime

    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_role="customer",
            action=action,
            target=target,
            detail=detail,
            ip=client_ip(request),
            created_at=datetime.utcnow(),
        )
    )


@router.get("/methods")
def methods():
    """Which sign-in options this server actually supports."""
    status = identity_service.provider_status()
    return {
        "phone": True,
        "google": status["google"],
        "apple": status["apple"],
        "otp_ttl_seconds": 60 * 6,
    }


@router.post("/signup", response_model=TokenResponse, status_code=201)
def signup(payload: SignupRequest, request: Request, db: DbSession):
    _limiter.check(f"signup:{client_ip(request)}")
    user = auth_service.create_customer(
        db,
        full_name=payload.full_name,
        phone=payload.phone,
        email=payload.email,
        password=payload.password,
    )
    _audit(db, request, "auth.signup", user.id, user.phone)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: DbSession):
    _limiter.check(f"login:{client_ip(request)}")
    key = (payload.identifier or "").strip().lower()
    _login_guard.check(f"login:{key}")
    try:
        user = auth_service.authenticate(db, payload.identifier, payload.password)
    except Exception:
        # only wrong passwords reach here: count them against the identifier
        _login_guard.fail(f"login:{key}")
        raise
    _login_guard.reset(f"login:{key}")
    _audit(db, request, "auth.login", user.id, user.role.value)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/otp/request", response_model=OtpRequestOut)
def otp_request(payload: OtpRequestIn, request: Request, db: DbSession):
    """Send a one time password to a mobile number (SMS gateway plugs in here)."""
    _otp_limiter.check(f"otp:{payload.phone}")
    result = identity_service.request_otp(db, payload.phone)
    _audit(db, request, "auth.otp_request", None, payload.phone)
    db.commit()
    return result


@router.post("/otp/verify", response_model=TokenResponse)
def otp_verify(payload: OtpVerifyIn, request: Request, db: DbSession):
    _otp_limiter.check(f"otpv:{payload.phone}")
    key = f"otpv:{payload.phone}"
    _otp_guard.check(key)
    try:
        user = identity_service.verify_otp(db, payload.phone, payload.code)
    except Exception:
        # wrong codes count against the number, capping code brute-force
        _otp_guard.fail(key)
        raise
    _otp_guard.reset(key)
    _audit(db, request, "auth.otp_login", user.id, payload.phone)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/oauth/{provider}", response_model=TokenResponse)
def oauth_login(provider: str, payload: ProviderTokenIn, request: Request, db: DbSession):
    """Sign in with a Google or Apple identity token verified server side."""
    _limiter.check(f"oauth:{provider}:{client_ip(request)}")
    user = identity_service.login_with_provider(db, provider, payload.id_token)
    _audit(db, request, "auth.oauth", user.id, provider)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.get("/apple/authorize")
def apple_authorize():
    redirect = f"{settings.public_base_url}/apple-callback.html"
    return {"url": identity_service.apple_authorize_url(redirect, state=secrets_state())}


def secrets_state() -> str:
    import secrets

    return secrets.token_urlsafe(16)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, request: Request, db: DbSession):
    _limiter.check(f"refresh:{client_ip(request)}")
    tokens = auth_service.rotate_refresh(db, payload.refresh_token, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/logout", status_code=200)
def logout(payload: LogoutRequest, db: DbSession):
    auth_service.revoke_refresh(db, payload.refresh_token)
    db.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser, db: DbSession):
    return auth_service.user_out(db, user)


@router.get("/check", response_model=UserOut)
def check_current(user: CurrentUser, db: DbSession):
    """Used by the dashboard gates to see whether the session is still good."""
    return auth_service.user_out(db, user)