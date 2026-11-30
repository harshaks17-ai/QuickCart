from __future__ import annotations

import uuid
from datetime import datetime

from mongoengine import (
    BooleanField,
    DateTimeField,
    DictField,
    EmbeddedDocument,
    EmbeddedDocumentField,
    EmbeddedDocumentListField,
    IntField,
    ListField,
    StringField,
)

from app.db.base import BaseDocument, EnumField, utcnow
from app.models.enums import (
    ExitTokenStatus,
    OrderStatus,
    PaymentMode,
    PaymentStatus,
)


class OrderItem(EmbeddedDocument):
    """One bill line. Embedded in the order; keeps its own name/barcode
    snapshot so a bill stays printable after the catalogue is cleared."""

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    # nullable: product may be deleted later, the line survives
    product_id = StringField(max_length=36)

    name = StringField(required=True, max_length=180)
    barcode = StringField(required=True, max_length=32)
    brand = StringField(max_length=80, default="")
    hsn_code = StringField(max_length=12, default="")
    gst_percent = IntField(default=0)
    unit = StringField(max_length=16, default="pc")

    qty = IntField(required=True)
    unit_price_paise = IntField(required=True)
    gross_paise = IntField(required=True)
    discount_paise = IntField(default=0)
    taxable_paise = IntField(default=0)
    gst_paise = IntField(default=0)
    total_paise = IntField(default=0)
    offer_tags = ListField(default=list)


class Payment(EmbeddedDocument):
    """A payment attempt on an order. Embedded: always read with the order."""

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    order_id = StringField(max_length=36)
    gateway = StringField(max_length=24, default="razorpay")
    gateway_order_id = StringField(max_length=64)
    gateway_payment_id = StringField(max_length=64)
    gateway_signature = StringField(max_length=255)
    amount_paise = IntField(required=True)
    currency = StringField(max_length=8, default="INR")
    status = EnumField(PaymentStatus, required=True)
    attempts = IntField(default=0)
    last_error = StringField(max_length=255)
    method = StringField(max_length=32)
    verified_at = DateTimeField()
    gateway_payload = DictField(default=dict)
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)


class Bill(EmbeddedDocument):
    """The tax invoice for an order (1:1). Embedded in the order."""

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    order_id = StringField(max_length=36)
    bill_no = StringField(required=True, max_length=32)
    branch_id = StringField(required=True, max_length=36)
    gstin = StringField(max_length=24, default="")
    issued_at = DateTimeField(required=True)
    pdf_path = StringField(max_length=255)


class ExitToken(EmbeddedDocument):
    """The scan-to-exit pass for an order (1:1). Embedded in the order."""

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    order_id = StringField(max_length=36)
    user_id = StringField(required=True, max_length=36)
    branch_id = StringField(required=True, max_length=36)
    token_hash = StringField(required=True, max_length=64)
    jti = StringField(required=True, max_length=64)
    status = EnumField(ExitTokenStatus, required=True)
    issued_at = DateTimeField(required=True)
    expires_at = DateTimeField(required=True)
    used_at = DateTimeField()
    used_by_id = StringField(max_length=36)
    failed_attempts = IntField(default=0)


class Order(BaseDocument):
    meta = {
        "collection": "orders",
        "indexes": [
            {"fields": ["order_no"], "unique": True},
            {"fields": ["checkout_key"], "unique": True, "sparse": True},
            "user_id",
            [("branch_id", 1), ("status", 1)],
            "status",
            "placed_at",
            # global lookups into the embedded children:
            {"fields": ["bill.bill_no"], "unique": True, "sparse": True},
            {"fields": ["payments.gateway_order_id"], "unique": True, "sparse": True},
            {"fields": ["exit_token.token_hash"], "unique": True, "sparse": True},
            {"fields": ["exit_token.jti"], "unique": True, "sparse": True},
            "exit_token.status",
            "items.barcode",  # top-seller reports unwind items
        ],
    }

    order_no = StringField(required=True, max_length=32)
    user_id = StringField(required=True, max_length=36)
    branch_id = StringField(required=True, max_length=36)
    cart_id = StringField(max_length=36)
    status = EnumField(OrderStatus, required=True)
    payment_mode = EnumField(PaymentMode, required=True)

    item_count = IntField(default=0)
    total_qty = IntField(default=0)

    subtotal_paise = IntField(default=0)
    discount_total_paise = IntField(default=0)
    taxable_paise = IntField(default=0)
    gst_total_paise = IntField(default=0)
    total_paise = IntField(default=0)
    saved_paise = IntField(default=0)

    offers_summary = ListField(default=list)
    applied_offer_ids = ListField(default=list)
    gst_breakup = ListField(default=list)
    checkout_key = StringField(max_length=80)

    placed_at = DateTimeField(required=True)
    paid_at = DateTimeField()
    completed_at = DateTimeField()
    cancelled_at = DateTimeField()
    exit_confirmed_at = DateTimeField()
    cancelled_reason = StringField(max_length=255)

    items = EmbeddedDocumentListField(OrderItem, default=list)
    payments = EmbeddedDocumentListField(Payment, default=list)
    bill = EmbeddedDocumentField(Bill)
    exit_token = EmbeddedDocumentField(ExitToken)


class BillCounter(BaseDocument):
    """Per-key document sequence (id is the branch key, not a UUID)."""

    meta = {"collection": "bill_counters"}

    id = StringField(primary_key=True)
    seq = IntField(default=0)

    @classmethod
    def next_seq(cls, key: str) -> int:
        """Atomically bump and return the sequence for `key`."""
        from mongoengine.connection import get_connection

        from app.db.session import active_db_name

        db = get_connection()[active_db_name()]
        row = db.bill_counters.find_one_and_update(
            {"_id": key},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=True,  # ReturnDocument.AFTER == True
        )
        return int(row["seq"])


class AuditLog(BaseDocument):
    meta = {
        "collection": "audit_logs",
        "indexes": ["action", "actor_id", "-created_at"],
    }

    actor_id = StringField(max_length=36)
    actor_role = StringField(max_length=16)
    action = StringField(required=True, max_length=80)
    target = StringField(max_length=120)
    detail = StringField()
    ip = StringField(max_length=64)
    created_at = DateTimeField(default=utcnow)


class AppSetting(BaseDocument):
    """Key/value app settings — the key IS the document id."""

    meta = {"collection": "app_settings"}

    id = StringField(primary_key=True)
    value = StringField(default="")
    updated_at = DateTimeField(default=utcnow)


class WebhookEvent(BaseDocument):
    """Idempotency record for gateway webhooks (event_id is unique)."""

    meta = {
        "collection": "webhook_events",
        "indexes": [{"fields": ["event_id"], "unique": True}],
    }

    event_id = StringField(required=True, max_length=120)
    event_type = StringField(required=True, max_length=64)
    payload = DictField(default=dict)
    processed_at = DateTimeField(default=utcnow)
    result = StringField(max_length=64, default="ok")


class CheckoutHold(BaseDocument):
    """Short-lived lock so one cart can't start two checkouts."""

    meta = {
        "collection": "checkout_holds",
        "indexes": ["cart_id", "expires_at"],
    }

    cart_id = StringField(required=True, max_length=36)
    created_at = DateTimeField(default=utcnow)
    expires_at = DateTimeField(required=True)
    used = BooleanField(default=False)
