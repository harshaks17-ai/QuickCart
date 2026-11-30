from __future__ import annotations

from mongoengine import (
    BooleanField,
    DateTimeField,
    IntField,
    StringField,
)

from app.db.base import BaseDocument, EnumField, utcnow
from app.models.enums import StockReason


class Store(BaseDocument):
    """A supermarket brand. One operator owns many of them."""

    meta = {
        "collection": "stores",
        "indexes": [
            {"fields": ["code"], "unique": True},
            "is_active",
        ],
    }

    name = StringField(max_length=120, required=True)
    code = StringField(max_length=24, required=True)
    logo_text = StringField(max_length=4, default="S2G")
    tagline = StringField(max_length=120, default="")
    accent = StringField(max_length=9, default="#FF5A1F")
    ink = StringField(max_length=9, default="#14181F")
    emblem = StringField(max_length=16, default="lens")
    logo_url = StringField(max_length=400)
    is_active = BooleanField(default=True)


class Branch(BaseDocument):
    meta = {
        "collection": "branches",
        "indexes": [
            {"fields": ["code"], "unique": True},
            "store_id",
            "city",
        ],
    }

    store_id = StringField(required=True, max_length=36)
    name = StringField(max_length=120, required=True)
    code = StringField(max_length=24, required=True)
    address = StringField(default="")
    city = StringField(max_length=80, default="")
    pincode = StringField(max_length=12, default="")
    phone = StringField(max_length=20, default="")
    gstin = StringField(max_length=24, default="")
    counter_count = IntField(default=1)
    is_active = BooleanField(default=True)


class Product(BaseDocument):
    meta = {
        "collection": "products",
        "indexes": [
            {"fields": ["barcode"], "unique": True},
            "supermarket_id",
            "category",
            "name",
        ],
    }

    supermarket_id = StringField(required=True, max_length=36)
    barcode = StringField(max_length=32, required=True)
    name = StringField(max_length=180, required=True)
    brand = StringField(max_length=80, default="")
    category = StringField(max_length=80, default="General")
    hsn_code = StringField(max_length=12, default="")
    gst_percent = IntField(default=5)
    unit = StringField(max_length=16, default="pc")
    mrp_paise = IntField(default=0)
    weight_g = IntField(default=0)
    image_hue = IntField(default=265)
    is_active = BooleanField(default=True)


class BranchProduct(BaseDocument):
    """Per-branch stock + price row. One per (branch, product)."""

    meta = {
        "collection": "branch_products",
        "indexes": [
            {"fields": ["branch_id", "product_id"], "unique": True},
            "product_id",
        ],
    }

    branch_id = StringField(required=True, max_length=36)
    product_id = StringField(required=True, max_length=36)
    price_paise = IntField(default=0)
    stock_qty = IntField(default=0)
    low_stock_threshold = IntField(default=5)
    batch_no = StringField(max_length=40)
    expiry_date = DateTimeField()
    manufactured_date = DateTimeField()


class StockMovement(BaseDocument):
    meta = {
        "collection": "stock_movements",
        "indexes": [
            [("branch_id", 1), ("created_at", -1)],
            "product_id",
        ],
    }

    branch_id = StringField(required=True, max_length=36)
    product_id = StringField(required=True, max_length=36)
    delta = IntField(required=True)
    balance_after = IntField(default=0)
    reason = EnumField(StockReason, required=True)
    ref_order_id = StringField(max_length=36)
    note = StringField(max_length=255)
    actor_id = StringField(max_length=36)
    created_at = DateTimeField(default=utcnow)
