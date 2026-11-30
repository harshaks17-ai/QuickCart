from __future__ import annotations

from datetime import datetime

from pymongo.database import Database

from app.core.errors import Conflict, Unauthorized
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    needs_rehash,
    utcnow,
    verify_password,
)
from app.models.catalog import Branch, Store
from app.models.enums import UserRole
from app.models.user import RefreshToken, User
from app.schemas.auth import TokenResponse, UserOut


def normalise_identifier(identifier: str) -> str:
    v = identifier.strip()
    if "@" in v:
        return v.lower()
    digits = "".join(ch for ch in v if ch.isdigit())
    return digits


def find_user(db: Database, identifier: str) -> User | None:
    ident = normalise_identifier(identifier)
    if not ident:
        return None
    if "@" in ident:
        return User.objects(email=ident).first()
    if ident.isdigit():
        return User.objects(phone=ident[-10:]).first()
    return None


def user_out(db: Database, user: User) -> UserOut:
    branch_name = None
    store_name = None
    if user.branch_id:
        branch = Branch.objects(id=user.branch_id).first()
        if branch is not None:
            branch_name = branch.name
            store = Store.objects(id=branch.store_id).first()
            store_name = store.name if store else None
    return UserOut(
        id=user.id,
        role=user.role.value,
        email=user.email,
        phone=user.phone,
        full_name=user.full_name,
        is_active=user.is_active,
        branch_id=user.branch_id,
        branch_name=branch_name,
        store_name=store_name,
        created_at=user.created_at,
    )


def issue_tokens(db: Database, user: User, user_agent: str | None = None) -> TokenResponse:
    from app.core.config import settings

    access, access_exp, _ = create_access_token(subject=user.id, role=user.role.value)
    refresh, refresh_exp, jti = create_refresh_token(subject=user.id)
    RefreshToken(
        user_id=user.id,
        jti=jti,
        expires_at=refresh_exp.replace(tzinfo=None),
        user_agent=(user_agent or "")[:255],
        created_at=utcnow(),
    ).save()
    user.last_login_at = utcnow()
    user.save()
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in=int((access_exp - utcnow()).total_seconds()),
        user=user_out(db, user),
    )


def rotate_refresh(db: Database, refresh_token: str, user_agent: str | None = None) -> TokenResponse:
    payload = decode_token(refresh_token, "refresh")
    jti = payload.get("jti")
    stored = RefreshToken.objects(jti=jti).first()
    if stored is None or stored.revoked_at is not None:
        raise Unauthorized("Session expired. Please sign in again.", code="refresh_invalid")
    if stored.expires_at < datetime.utcnow():
        raise Unauthorized("Session expired. Please sign in again.", code="refresh_expired")

    user = User.objects(id=stored.user_id).first()
    if user is None:
        raise Unauthorized("Account not found.", code="user_missing")
    if not user.is_active:
        raise Unauthorized("This account has been deactivated.", code="account_disabled")

    stored.revoked_at = utcnow()
    stored.save()
    return issue_tokens(db, user, user_agent)


def revoke_refresh(db: Database, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    try:
        payload = decode_token(refresh_token, "refresh")
    except Unauthorized:
        return
    stored = RefreshToken.objects(jti=payload.get("jti")).first()
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        stored.save()


def revoke_all(db: Database, user_id: str) -> int:
    now = utcnow()
    return int(
        RefreshToken.objects(user_id=user_id, revoked_at=None).update(
            set__revoked_at=now
        )
        or 0
    )


def create_customer(db: Database, *, full_name: str, phone: str, email: str | None, password: str) -> User:
    if User.objects(phone=phone).first():
        raise Conflict("That mobile number is already registered.", code="phone_taken")
    if email and User.objects(email=email.lower()).first():
        raise Conflict("That email is already registered.", code="email_taken")
    user = User(
        role=UserRole.CUSTOMER,
        full_name=full_name.strip(),
        phone=phone,
        email=(email or "").lower() or None,
        password_hash=hash_password(password),
        is_active=True,
    )
    user.save()
    return user


def authenticate(db: Database, identifier: str, password: str) -> User:
    user = find_user(db, identifier)
    if user is None or not verify_password(password, user.password_hash):
        raise Unauthorized("Wrong mobile number or password.", code="bad_credentials")
    if not user.is_active:
        raise Unauthorized("This account has been deactivated.", code="account_disabled")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        user.save()
    return user
