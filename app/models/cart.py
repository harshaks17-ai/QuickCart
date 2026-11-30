from __future__ import annotations

import uuid

from mongoengine import (
    DateTimeField,
    EmbeddedDocument,
    EmbeddedDocumentListField,
    IntField,
    StringField,
)

from app.db.base import BaseDocument, EnumField, utcnow
from app.models.enums import CartStatus


class CartItem(EmbeddedDocument):
    """A line in a cart. Embedded: it never exists without its cart."""

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    product_id = StringField(required=True, max_length=36)
    qty = IntField(default=1)
    added_unit_price_paise = IntField(default=0)
    created_at = DateTimeField(default=utcnow)


class Cart(BaseDocument):
    meta = {
        "collection": "carts",
        "indexes": [
            [("user_id", 1), ("branch_id", 1), ("status", 1)],
            "user_id",
        ],
    }

    user_id = StringField(required=True, max_length=36)
    branch_id = StringField(required=True, max_length=36)
    status = EnumField(CartStatus, default=CartStatus.ACTIVE)
    last_price_hash = StringField(max_length=64)
    items = EmbeddedDocumentListField(CartItem, default=list)
