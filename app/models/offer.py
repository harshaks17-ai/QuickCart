from __future__ import annotations

from mongoengine import (
    BooleanField,
    DateTimeField,
    IntField,
    ListField,
    StringField,
)

from app.db.base import BaseDocument, EnumField
from app.models.enums import OfferType


class Offer(BaseDocument):
    meta = {
        "collection": "offers",
        "indexes": [
            "branch_id",
            "is_active",
            "product_ids",  # multikey: "which offers cover this product?"
        ],
    }

    name = StringField(max_length=120, required=True)
    description = StringField(default="")
    offer_type = EnumField(OfferType, required=True)
    branch_id = StringField(max_length=36)
    discount_percent = IntField(default=0)
    discount_paise = IntField(default=0)
    buy_qty = IntField(default=0)
    get_qty = IntField(default=0)
    min_qty = IntField(default=1)
    combo_price_paise = IntField(default=0)
    priority = IntField(default=100)
    is_stackable = BooleanField(default=False)
    max_discount_paise = IntField()
    is_active = BooleanField(default=True)
    valid_from = DateTimeField()
    valid_to = DateTimeField()
    # empty list == store-wide offer (matches the old OfferProduct join table)
    product_ids = ListField(StringField(max_length=36), default=list)
