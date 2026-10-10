from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.models.enums import OfferType
from app.schemas.common import CamelBase, ORMBase, validate_password_strength, validate_phone


class UserAdminOut(ORMBase):
    id: str
    role: str
    email: str | None
    phone: str | None
    full_name: str
    is_active: bool
    branch_id: str | None
    branch_name: str | None = None
    created_at: datetime | None = None
    last_login_at: datetime | None = None


class UserAdminUpdate(CamelBase):
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=80)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    branch_id: str | None = Field(default=None, max_length=64)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return None if v is None else validate_password_strength(v)


class StaffCreate(CamelBase):
    full_name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=15)
    email: str | None = Field(default=None, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    branch_id: str = Field(min_length=8, max_length=64)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return validate_phone(v)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return validate_password_strength(v)


class StoreCreate(CamelBase):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=24, pattern="^[A-Za-z0-9_\-]+$")
    logo_text: str = Field(default="S2G", min_length=1, max_length=4)


class BranchCreate(CamelBase):
    store_id: str = Field(min_length=8, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=24, pattern="^[A-Za-z0-9_\-]+$")
    address: str = Field(default="", max_length=400)
    city: str = Field(default="", max_length=80)
    pincode: str = Field(default="", max_length=12)
    phone: str = Field(default="", max_length=20)
    gstin: str = Field(default="", max_length=24)
    counter_count: int = Field(default=1, ge=1, le=50)


class ProductCreate(CamelBase):
    supermarket_id: str | None = Field(default=None, max_length=64)
    barcode: str = Field(min_length=8, max_length=32, pattern="^[0-9A-Za-z\-]+$")
    name: str = Field(min_length=2, max_length=180)
    brand: str = Field(default="", max_length=80)
    category: str = Field(default="General", max_length=80)
    hsn_code: str = Field(default="", max_length=12)
    gst_percent: int = Field(default=5, ge=0, le=28)
    unit: str = Field(default="pc", max_length=16)
    mrp_paise: int = Field(default=0, ge=0, le=10_000_000)
    image_hue: int = Field(default=20, ge=0, le=360)
    is_active: bool = True


class ProductOut(ProductCreate):
    id: str
    supermarket_name: str | None = None


class StoreCreate(CamelBase):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=24, pattern="^[A-Za-z0-9_\-]+$")
    logo_text: str = Field(default="S2G", min_length=1, max_length=4)
    tagline: str = Field(default="", max_length=120)
    accent: str = Field(default="#FF5A1F", max_length=9)
    ink: str = Field(default="#14181F", max_length=9)


class ProductUpdate(CamelBase):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    brand: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=80)
    hsn_code: str | None = Field(default=None, max_length=12)
    gst_percent: int | None = Field(default=None, ge=0, le=28)
    mrp_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    is_active: bool | None = None


class BranchPriceUpdate(CamelBase):
    branch_id: str = Field(min_length=8, max_length=64)
    price_paise: int = Field(ge=0, le=10_000_000)


class OfferCreate(CamelBase):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    offer_type: OfferType
    product_ids: list[str] = Field(min_length=1, max_length=100)
    branch_id: str | None = None
    discount_percent: int = Field(default=0, ge=0, le=100)
    discount_paise: int = Field(default=0, ge=0, le=10_000_000)
    buy_qty: int = Field(default=0, ge=0, le=99)
    get_qty: int = Field(default=0, ge=0, le=99)
    combo_price_paise: int = Field(default=0, ge=0, le=10_000_000)
    min_qty: int = Field(default=1, ge=1, le=99)
    priority: int = Field(default=100, ge=1, le=999)
    is_stackable: bool = False
    max_discount_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    is_active: bool = True


class OfferOut(ORMBase):
    id: str
    name: str
    description: str
    offer_type: str
    branch_id: str | None
    discount_percent: int
    discount_paise: int
    buy_qty: int
    get_qty: int
    combo_price_paise: int
    priority: int
    is_stackable: bool
    max_discount_paise: int | None
    is_active: bool
    product_ids: list[str] = []


class AdminOverview(CamelBase):
    customers_total: int
    customers_active: int
    stores_total: int
    branches_total: int
    staff_total: int
    products_total: int
    orders_total: int
    orders_today: int
    revenue_today_paise: int
    revenue_month_paise: int
    pending_cash_orders: int
    low_stock_items: int


class AdminUserList(CamelBase):
    users: list[UserAdminOut]
    total: int