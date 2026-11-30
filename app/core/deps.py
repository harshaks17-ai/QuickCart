from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from pymongo.database import Database

from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_token
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User

DbSession = Annotated[Database, Depends(get_db)]


def get_current_user(request: Request, db: DbSession) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise Unauthorized("Sign in to continue.", code="missing_token")
    token = header.split(" ", 1)[1].strip()
    payload = decode_token(token, "access")
    user = User.objects(id=payload.get("sub")).first()
    if user is None:
        raise Unauthorized("Account not found.", code="user_missing")
    if not user.is_active:
        raise Forbidden("This account has been deactivated.", code="account_disabled")
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole):
    def _dep(user: CurrentUser) -> User:
        if user.role not in roles:
            raise Forbidden("Your role cannot access this resource.", code="role_forbidden")
        return user

    return _dep


def store_staff(user: CurrentUser) -> User:
    if user.role is not UserRole.STORE:
        raise Forbidden("Store staff access only.", code="role_forbidden")
    if not user.branch_id:
        raise Forbidden("Your account is not linked to a branch.", code="branch_unlinked")
    return user


def gate_staff(user: CurrentUser) -> User:
    """Exit-gate verification: the gate desk has its own login."""
    if user.role is not UserRole.GATE:
        raise Forbidden("Exit gate access only.", code="role_forbidden")
    if not user.branch_id:
        raise Forbidden("Your account is not linked to a branch.", code="branch_unlinked")
    return user


def cashier_staff(user: CurrentUser) -> User:
    """Cash counter: the cashier desk has its own login."""
    if user.role is not UserRole.CASHIER:
        raise Forbidden("Cash counter access only.", code="role_forbidden")
    if not user.branch_id:
        raise Forbidden("Your account is not linked to a branch.", code="branch_unlinked")
    return user


def admin_only(user: CurrentUser) -> User:
    if user.role is not UserRole.ADMIN:
        raise Forbidden("Administrator access only.", code="role_forbidden")
    return user


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]
