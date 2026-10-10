from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession, client_ip
from app.core.ratelimit import RateLimiter
from app.models.order import AuditLog
from app.schemas.auth import LoginRequest, LogoutRequest, RefreshRequest, SignupRequest, TokenResponse, UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])

_limiter = RateLimiter(settings.rate_limit_auth_per_minute, 60)


def _audit(db, request: Request, action: str, actor_id: str | None, target: str | None, detail: str | None) -> None:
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
    _audit(db, request, "auth.signup", user.id, user.phone, None)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: DbSession):
    _limiter.check(f"login:{client_ip(request)}")
    user = auth_service.authenticate(db, payload.identifier, payload.password)
    _audit(db, request, "auth.login", user.id, user.role.value, None)
    tokens = auth_service.issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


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