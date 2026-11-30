from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from app.core.config import settings
from app.db.base import utcnow
from app.models.catalog import Branch
from app.models.enums import OrderStatus, PaymentStatus
from app.models.order import Order
from app.services import payments as gateway
from app.services.billing import issue_bill
from app.services.checkout import decrement_stock
from app.services.exits import issue_exit_token

log = logging.getLogger("scan2go.verifier")

STALE_AFTER_SECONDS = 45


def verify_once() -> dict:
    """One reconciliation pass. Returns a small summary dict (used by tests + /health)."""
    summary = {"checked": 0, "confirmed": 0, "failed": 0}
    try:
        cutoff = datetime.utcnow() - timedelta(seconds=STALE_AFTER_SECONDS)
        # payments are embedded in their order: match orders holding a stale,
        # still-unconfirmed payment, then pick the exact line(s) in Python
        pending_orders = list(
            Order.objects(
                __raw__={
                    "payments": {
                        "$elemMatch": {
                            "status": {
                                "$in": [
                                    PaymentStatus.CREATED.value,
                                    PaymentStatus.ATTEMPTED.value,
                                ]
                            },
                            "updated_at": {"$lte": cutoff},
                        }
                    }
                }
            ).limit(50)
        )

        for order in pending_orders:
            for payment in order.payments:
                if payment.status not in (PaymentStatus.CREATED, PaymentStatus.ATTEMPTED):
                    continue
                if payment.updated_at is None or payment.updated_at > cutoff:
                    continue
                summary["checked"] += 1
                if order.status in (
                    OrderStatus.PAID,
                    OrderStatus.COMPLETED,
                    OrderStatus.CANCELLED,
                ):
                    continue
                if payment.attempts >= settings.payment_verify_max_attempts:
                    payment.status = PaymentStatus.FAILED
                    payment.last_error = "No confirmation received before timeout"
                    payment.updated_at = utcnow()
                    order.save()
                    summary["failed"] += 1
                    continue
                if payment.gateway == "simulated":
                    payment.attempts += 1
                    payment.last_error = "Awaiting client confirmation"
                    payment.updated_at = utcnow()
                    order.save()
                    continue

                remote = gateway.fetch_payment(payment.gateway_order_id)
                if not gateway.payment_is_captured(remote):
                    payment.attempts += 1
                    payment.last_error = "Gateway status not captured yet"
                    payment.updated_at = utcnow()
                    order.save()
                    continue

                remote_amount = int(remote.get("amount", 0)) if remote else 0
                if remote_amount != payment.amount_paise:
                    payment.status = PaymentStatus.FAILED
                    payment.last_error = "Amount mismatch at gateway"
                    payment.updated_at = utcnow()
                    order.save()
                    summary["failed"] += 1
                    continue

                try:
                    decrement_stock(None, order, None)
                    payment.status = PaymentStatus.VERIFIED
                    payment.gateway_payment_id = remote.get("id") if remote else None
                    payment.method = (remote.get("method") or "")[:32] or None
                    payment.verified_at = datetime.utcnow()
                    payment.last_error = None
                    payment.updated_at = utcnow()
                    order.status = OrderStatus.PAID
                    order.paid_at = datetime.utcnow()
                    branch = Branch.objects(id=order.branch_id).first()
                    if branch is not None:
                        issue_bill(None, order, branch)
                    issue_exit_token(None, order)
                    # one atomic write carries payment + status + bill + token
                    order.save()
                    summary["confirmed"] += 1
                    log.info("background verification confirmed order %s", order.order_no)
                except Exception:
                    log.exception("background verification failed for order %s", order.order_no)
                    summary["failed"] += 1
    except Exception:  # pragma: no cover
        log.exception("verification sweep error")
    return summary


async def _loop(stop: asyncio.Event) -> None:
    interval = max(5, settings.payment_verify_interval_seconds)
    log.info("payment verification worker started (every %ss)", interval)
    while not stop.is_set():
        try:
            await asyncio.to_thread(verify_once)
        except asyncio.CancelledError:
            break
        except Exception:  # pragma: no cover
            log.exception("verification worker crashed; continuing")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
    log.info("payment verification worker stopped")


def start_worker(app) -> asyncio.Task:
    stop = asyncio.Event()
    task = asyncio.create_task(_loop(stop))
    app.state.verify_stop = stop
    app.state.verify_task = task
    return task


async def stop_worker(app) -> None:
    stop = getattr(app.state, "verify_stop", None)
    task = getattr(app.state, "verify_task", None)
    if stop is not None:
        stop.set()
    if task is not None:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
