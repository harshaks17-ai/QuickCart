from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import CamelBase
from app.schemas.shop import AppliedOfferOut, CartLineOut, GstSlabOut


class CheckoutRequest(CamelBase):
    payment_mode: str = Field(pattern="^(online|cash)$")
    idempotency_key: str = Field(min_length=8, max_length=80)


class GatewayOrderOut(CamelBase):
    order_id: str
    order_no: str
    gateway: str
    gateway_order_id: str
    amount_paise: int
    currency: str
    key_id: str | None = None
    simulated: bool = False
    mode: str = "online"


class PaymentConfirmRequest(CamelBase):
    gateway_order_id: str = Field(min_length=4, max_length=64)
    gateway_payment_id: str = Field(min_length=4, max_length=64)
    gateway_signature: str = Field(min_length=8, max_length=255)
    method: str | None = Field(default=None, max_length=32)


class OrderItemOut(CamelBase):
    product_id: str
    name: str
    barcode: str
    brand: str
    hsn_code: str
    unit: str
    qty: int
    unit_price_paise: int
    gross_paise: int
    discount_paise: int
    taxable_paise: int
    gst_paise: int
    total_paise: int
    offer_tags: list[str] = []


class BillOut(CamelBase):
    bill_no: str
    issued_at: datetime
    gstin: str
    pdf_url: str


class ExitTokenOut(CamelBase):
    code: str
    expires_at: datetime
    ttl_seconds: int
    status: str


class OrderOut(CamelBase):
    order_id: str
    order_no: str
    status: str
    payment_mode: str
    branch_id: str
    branch_name: str
    store_name: str
    item_count: int
    total_qty: int
    subtotal_paise: int
    discount_total_paise: int
    taxable_paise: int
    gst_total_paise: int
    total_paise: int
    saved_paise: int
    placed_at: datetime
    paid_at: datetime | None = None
    completed_at: datetime | None = None
    bill: BillOut | None = None
    exit_token: ExitTokenOut | None = None
    payment_status: str | None = None


class OrderDetailOut(OrderOut):
    items: list[OrderItemOut]
    applied_offers: list[AppliedOfferOut]
    gst_breakup: list[GstSlabOut]
    customer_name: str
    customer_phone: str | None = None
    can_download_pdf: bool = True


class OrderSummaryOut(CamelBase):
    orders: list[OrderOut]
    total_orders: int


class PaymentStatusOut(CamelBase):
    order_id: str
    order_no: str
    status: str
    payment_status: str
    attempts: int
    verified: bool
    bill_no: str | None = None
    exit_code: str | None = None
    message: str


__all__ = [
    "CheckoutRequest",
    "GatewayOrderOut",
    "PaymentConfirmRequest",
    "OrderItemOut",
    "BillOut",
    "ExitTokenOut",
    "OrderOut",
    "OrderDetailOut",
    "OrderSummaryOut",
    "PaymentStatusOut",
    "CartLineOut",
]