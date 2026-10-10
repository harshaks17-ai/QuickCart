from __future__ import annotations

import json
import logging
from datetime import datetime

from fastapi import APIRouter, Header, Request
from sqlalchemy import select

from app.core.deps import DbSession
from app.core.errors import Unauthorized
from app.models.catalog import Branch
from app.models.enums import OrderStatus, PaymentStatus
from app.models.order import Order, Payment, WebhookEvent
from app.services import payments as gateway
from app.services.billing import issue_bill
from app.services.checkout import decrement_stock
from app.services.exits import issue_exit_token

log = logging.getLogger("scan2go.webhook")

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])

CAPTURE_EVENTS = {"payment.captured", "order.paid"}


@router.post("/razorpay", status_code=200)
async def razorpay_webhook(
    request: Request,
    db: DbSession,
    x_razorpay_signature: str | None = Header(default=None),
):
    raw = await request.body()
    if not gateway.verify_webhook_signature(raw, x_razorpay_signature):
        log.warning("rejected webhook with bad signature")
        raise Unauthorized("Invalid webhook signature.", code="webhook_signature_invalid")

    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise Unauthorized("Malformed webhook body.", code="webhook_body_invalid")

    event = str(payload.get("event", "unknown"))
    entity = (payload.get("payload") or {}).get("payment", {}).get("entity") or {}
    event_id = str(payload.get("event_id") or entity.get("id") or "")[:120]

    if event_id:
        seen = db.scalars(select(WebhookEvent).where(WebhookEvent.event_id == event_id)).first()
        if seen is not None:
            return {"ok": True, "duplicate": True}

    gateway_order_id = entity.get("order_id")
    if gateway_order_id and event in CAPTURE_EVENTS:
        _apply_capture(db, str(gateway_order_id), entity, event)

    if event_id:
        db.add(
            WebhookEvent(
                event_id=event_id,
                event_type=event,
                payload=payload,
                processed_at=datetime.utcnow(),
                result="ok",
            )
        )
    db.commit()
    return {"ok": True}


def _apply_capture(db, gateway_order_id: str, entity: dict, event: str) -> None:
    payment = db.scalars(
        select(Payment).where(Payment.gateway_order_id == gateway_order_id)
    ).first()
    if payment is None:
        log.info("webhook %s for unknown order %s", event, gateway_order_id)
        return
    order = db.get(Order, payment.order_id)
    if order is None or order.status in (OrderStatus.PAID, OrderStatus.COMPLETED, OrderStatus.CANCELLED):
        return
    if int(entity.get("amount", 0) or 0) != payment.amount_paise:
        payment.last_error = "Webhook amount mismatch"
        payment.status = PaymentStatus.FAILED
        db.flush()
        return

    decrement_stock(db, order, None)
    payment.status = PaymentStatus.VERIFIED
    payment.gateway_payment_id = entity.get("id") or payment.gateway_payment_id
    payment.method = str(entity.get("method") or "")[:32] or payment.method
    payment.verified_at = datetime.utcnow()
    payment.last_error = None
    order.status = OrderStatus.PAID
    order.paid_at = datetime.utcnow()
    db.flush()

    branch = db.get(Branch, order.branch_id)
    if branch is not None:
        issue_bill(db, order, branch)
    issue_exit_token(db, order)
    db.flush()
    log.info("webhook %s confirmed order %s", event, order.order_no)