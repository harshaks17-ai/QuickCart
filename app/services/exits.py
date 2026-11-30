from __future__ import annotations

import logging
from datetime import datetime, timedelta

from mongoengine import NotUniqueError
from pymongo.database import Database

from app.core.config import settings
from app.core.errors import Conflict, NotFound
from app.core.security import epoch, hash_token, new_jti, sign_exit_payload, utcnow
from app.models.enums import ExitTokenStatus, OrderStatus
from app.models.order import ExitToken, Order

log = logging.getLogger("scan2go.exits")


def token_code(token: ExitToken) -> str:
    return sign_exit_payload(
        {"o": token.order_id, "j": token.jti, "x": epoch(token.expires_at)}
    )


def issue_exit_token(db: Database, order: Order, ttl_seconds: int | None = None) -> tuple[ExitToken, str]:
    existing = order.exit_token
    if existing is not None and existing.status is ExitTokenStatus.ACTIVE and existing.expires_at > utcnow():
        return existing, token_code(existing)
    if existing is not None:
        if existing.status is ExitTokenStatus.USED:
            # the pass was already scanned at the gate. Minting a second one
            # would let the same basket out of the store twice.
            raise Conflict("This exit pass was already used.", code="exit_token_used")
        order.exit_token = None

    ttl = ttl_seconds or settings.exit_token_ttl_seconds
    issued = utcnow()
    expires = issued + timedelta(seconds=ttl)
    token = ExitToken(
        order_id=order.id,
        user_id=order.user_id,
        branch_id=order.branch_id,
        token_hash="pending",
        jti=new_jti(),
        status=ExitTokenStatus.ACTIVE,
        issued_at=issued,
        expires_at=expires,
    )
    order.exit_token = token

    code = token_code(token)
    token.token_hash = hash_token(code)
    try:
        # one atomic write: the whole token lives inside the order document
        order.save()
    except NotUniqueError:
        order.exit_token = existing  # put things back like a rollback would
        raise Conflict("Exit pass could not be issued. Try again.", code="exit_issue_failed")
    return token, code


def exit_code_for(db: Database, order: Order) -> str | None:
    token = order.exit_token
    if token is None or token.status is not ExitTokenStatus.ACTIVE:
        return None
    return token_code(token)


SHORT_PREFIX = "S2GO1:"


def short_code(token: ExitToken) -> str:
    """Compact payload for the QR image - the jti is a 128 bit unguessable token."""
    return f"{SHORT_PREFIX}{token.jti}"


def _decode(code: str) -> dict:
    from app.core.errors import Unauthorized
    from app.core.security import verify_exit_payload

    try:
        return verify_exit_payload(code.strip())
    except Unauthorized as exc:
        raise NotFound("Invalid exit pass.", code="exit_token_invalid") from exc


def _order_for_jti(jti: str) -> Order | None:
    return Order.objects(exit_token__jti=jti).first()


def resolve_exit_token(db: Database, code: str) -> ExitToken | None:
    """Find the pass a code points at, without consuming it.

    The gate desk needs this: a pass that was already scanned (or has expired)
    still belongs to a real basket, and the staff member must be able to see
    what the customer is carrying before they wave them through.
    """
    raw = (code or "").strip()
    if not raw:
        return None

    if raw.startswith(SHORT_PREFIX):
        jti = raw[len(SHORT_PREFIX):]
        if not jti or len(jti) > 64:
            return None
        order = _order_for_jti(jti)
        return order.exit_token if order else None

    try:
        payload = _decode(raw)
    except NotFound:
        return None
    jti = payload.get("j")
    if not jti:
        return None
    order = _order_for_jti(jti)
    if order is None:
        return None
    token = order.exit_token
    if token.order_id != payload.get("o") or hash_token(raw) != token.token_hash:
        return None
    return token


def consume_exit_token(db: Database, code: str, staff_id: str | None, branch_id: str) -> ExitToken:
    raw = (code or "").strip()

    if raw.startswith(SHORT_PREFIX):
        jti = raw[len(SHORT_PREFIX):]
        if not jti or len(jti) > 64:
            raise NotFound("Invalid exit pass.", code="exit_token_invalid")
        return _consume(db, jti, None, staff_id, branch_id)

    payload = _decode(raw)
    order_id = payload.get("o")
    jti = payload.get("j")
    if not order_id or not jti:
        raise NotFound("Invalid exit pass.", code="exit_token_invalid")

    order = _order_for_jti(jti)
    if order is None:
        log.warning("exit token jti %s not found", jti)
        raise NotFound("Invalid exit pass.", code="exit_token_missing")
    token = order.exit_token
    if token.order_id != order_id or hash_token(raw) != token.token_hash:
        log.warning("exit token payload mismatch")
        Order.objects(id=order.id).update_one(inc__exit_token__failed_attempts=1)
        raise NotFound("Invalid exit pass.", code="exit_token_invalid")
    return _consume(db, jti, token, staff_id, branch_id)


def _consume(
    db: Database, jti: str, token: ExitToken | None, staff_id: str | None, branch_id: str
) -> ExitToken:
    if token is None:
        order = _order_for_jti(jti)
        token = order.exit_token if order else None
    if token is None:
        raise NotFound("Invalid exit pass.", code="exit_token_missing")
    if token.branch_id != branch_id:
        raise Conflict("This pass belongs to another branch.", code="wrong_branch")
    if token.status is ExitTokenStatus.USED:
        raise Conflict("This exit pass was already used.", code="exit_token_used")
    if token.status is ExitTokenStatus.REVOKED:
        raise Conflict("This exit pass was revoked.", code="exit_token_revoked")
    if token.expires_at < utcnow():
        Order.objects(id=token.order_id).update_one(
            set__exit_token__status=ExitTokenStatus.EXPIRED
        )
        raise Conflict("This exit pass expired.", code="exit_token_expired")

    now = utcnow()
    # atomic consume: only fires while the pass is still ACTIVE+unused, and it
    # completes the order in the same single-document write
    consumed = Order.objects(
        id=token.order_id,
        exit_token__jti=jti,
        exit_token__status=ExitTokenStatus.ACTIVE,
        exit_token__used_at=None,
    ).update_one(
        set__exit_token__status=ExitTokenStatus.USED,
        set__exit_token__used_at=now,
        set__exit_token__used_by_id=staff_id,
        set__status=OrderStatus.COMPLETED,
        set__completed_at=now,
        set__exit_confirmed_at=now,
    )
    if not consumed:
        raise Conflict("This exit pass was already used.", code="exit_token_used")

    order = Order.objects(id=token.order_id).first()
    return order.exit_token


def expire_stale_tokens(db: Database) -> int:
    result = Order.objects(
        exit_token__status=ExitTokenStatus.ACTIVE,
        exit_token__expires_at__lt=datetime.utcnow(),
    ).update(set__exit_token__status=ExitTokenStatus.EXPIRED)
    return int(result or 0)
