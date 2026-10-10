from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from typing import Any

from app.core.config import settings

log = logging.getLogger("scan2go.payments")

RAZORPAY_SIGNATURE_TEMPLATE = "{order_id}|{payment_id}"
SIMULATED_SIGNATURE_TEMPLATE = "{order_id}|{payment_id}"


@dataclass
class GatewayOrder:
    gateway: str
    gateway_order_id: str
    amount_paise: int
    currency: str = "INR"
    key_id: str | None = None
    simulated: bool = False
    signature_secret: str | None = None


def gateway_name() -> str:
    return "razorpay" if settings.razorpay_enabled else "simulated"


def simulated_secret(order_id: str) -> str:
    """Per-order signing secret for the offline TEST gateway (never real money)."""
    return hmac.new(
        settings.secret_key.encode(), f"sim:{order_id}".encode(), hashlib.sha256
    ).hexdigest()


def _client() -> Any | None:
    if not settings.razorpay_enabled:
        return None
    try:
        import razorpay  # type: ignore

        return razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))
    except Exception:  # pragma: no cover - defensive
        log.exception("Razorpay SDK unavailable; falling back to simulated gateway")
        return None


def create_gateway_order(receipt: str, amount_paise: int, notes: dict[str, str] | None = None) -> GatewayOrder:
    client = _client()
    if client is None:
        return GatewayOrder(
            gateway="simulated",
            gateway_order_id=f"order_{receipt}",
            amount_paise=amount_paise,
            key_id="simulated_test_key",
            simulated=True,
            signature_secret=simulated_secret(receipt),
        )
    try:
        payload = client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": receipt,
                "notes": notes or {},
                "payment_capture": 1,
            }
        )
        return GatewayOrder(
            gateway="razorpay",
            gateway_order_id=payload["id"],
            amount_paise=int(payload.get("amount", amount_paise)),
            key_id=settings.razorpay_key_id,
            simulated=False,
        )
    except Exception as exc:  # pragma: no cover - network/credential failure
        log.exception("Razorpay order.create failed")
        raise RuntimeError(f"Gateway order creation failed: {exc}") from exc


def expected_signature(order_id: str, payment_id: str, secret: str) -> str:
    msg = SIMULATED_SIGNATURE_TEMPLATE.format(order_id=order_id, payment_id=payment_id)
    return hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()


def verify_signature(order_id: str, payment_id: str, signature: str, secret: str) -> bool:
    expected = expected_signature(order_id, payment_id, secret)
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def verify_webhook_signature(raw_body: bytes, signature: str | None) -> bool:
    if not settings.razorpay_webhook_secret:
        return False
    if not signature:
        return False
    expected = hmac.new(
        settings.razorpay_webhook_secret.encode(), raw_body or b"", hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def fetch_payment(gateway_order_id: str) -> dict | None:
    """Server-to-server status check. None means 'not found at the gateway'."""
    client = _client()
    if client is None:
        return None
    try:
        return client.payment.fetch(gateway_order_id)
    except Exception:  # pragma: no cover
        log.exception("Gateway fetch failed for %s", gateway_order_id)
        return None


def payment_is_captured(payment: dict | None) -> bool:
    if not payment:
        return False
    return str(payment.get("status", "")).lower() in {"captured", "authorized", "paid"}