from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.schemas.common import CamelBase, ORMBase


class StoreOut(ORMBase):
    id: str
    name: str
    code: str
    logo_text: str
    tagline: str = ""
    accent: str = "#FF5A1F"
    ink: str = "#14181F"
    emblem: str = "lens"
    logo_url: str | None = None
    is_active: bool
    branches: list["BranchOut"] = []


class CityOut(CamelBase):
    name: str
    state: str
    store_count: int
    branch_count: int
    stores: list["StoreOut"] = []


class StoreSearchOut(CamelBase):
    query: str
    cities: list[str] = []
    stores: list[StoreOut] = []


class BranchOut(ORMBase):
    id: str
    store_id: str
    name: str
    code: str
    address: str
    city: str
    pincode: str
    phone: str
    gstin: str
    counter_count: int
    is_active: bool


StoreOut.model_rebuild()


class ProductOut(ORMBase):
    id: str
    barcode: str
    name: str
    brand: str
    category: str
    hsn_code: str
    gst_percent: int
    unit: str
    mrp_paise: int
    image_hue: int = 20
    is_active: bool


class ScanResultOut(CamelBase):
    found: bool
    product_id: str | None = None
    barcode: str
    name: str | None = None
    brand: str | None = None
    unit: str | None = None
    category: str | None = None
    hsn_code: str | None = None
    gst_percent: int | None = None
    mrp_paise: int | None = None
    price_paise: int | None = None
    stock_qty: int | None = None
    in_cart_qty: int | None = None
    weight_g: int | None = None
    manufactured_date: str | None = None
    expiry_date: str | None = None
    offers: list["OfferChip"] = []


class OfferChip(CamelBase):
    id: str
    name: str
    offer_type: str
    detail: str
    product_ids: list[str] = []


class CartLineOut(CamelBase):
    product_id: str
    barcode: str
    name: str
    brand: str
    unit: str
    qty: int
    unit_price_paise: int
    mrp_paise: int
    gst_percent: int
    gross_paise: int
    discount_paise: int
    taxable_paise: int
    gst_paise: int
    total_paise: int
    offer_tags: list[str] = []
    stock_qty: int = 0
    price_changed: bool = False
    current_price_paise: int = 0
    available_qty: int = 0
    weight_g: int = 0
    total_weight_g: int = 0
    manufactured_date: str | None = None
    expiry_date: str | None = None


class GstSlabOut(CamelBase):
    gst_percent: int
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    total_paise: int


class AppliedOfferOut(CamelBase):
    offer_id: str
    name: str
    offer_type: str
    discount_paise: int


class CartOut(CamelBase):
    cart_id: str
    branch_id: str
    branch_name: str
    store_name: str
    status: str
    lines: list[CartLineOut]
    applied_offers: list[AppliedOfferOut]
    gst_breakup: list[GstSlabOut]
    item_count: int
    total_qty: int
    subtotal_paise: int
    discount_total_paise: int
    taxable_paise: int
    gst_total_paise: int
    total_paise: int
    saved_paise: int
    total_weight_g: int = 0
    updated_at: datetime | None = None


class AddItemRequest(CamelBase):
    barcode: str = Field(min_length=6, max_length=32)
    qty: int = Field(default=1, ge=1, le=99)


class SetQtyRequest(CamelBase):
    qty: int = Field(ge=0, le=99)


class RemoveItemRequest(CamelBase):
    product_id: str | None = None
    barcode: str | None = None


class SelectBranchRequest(CamelBase):
    branch_id: str = Field(min_length=8, max_length=64)

    @field_validator("branch_id")
    @classmethod
    def _fmt(cls, v: str) -> str:
        return v.strip()


class ProductSearchOut(CamelBase):
    query: str
    items: list["CatalogItemOut"]


class CatalogItemOut(CamelBase):
    product_id: str
    barcode: str
    name: str
    brand: str
    category: str
    unit: str
    price_paise: int
    mrp_paise: int
    stock_qty: int
    gst_percent: int


ProductSearchOut.model_rebuild()


class RestockRequest(CamelBase):
    barcode: str = Field(min_length=6, max_length=32)
    quantity: int = Field(ge=1, le=100000)
    price_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    batch_no: str | None = Field(default=None, max_length=40)
    weight_g: int | None = Field(default=None, ge=0, le=100_000)
    manufactured_date: str | None = None
    expiry_date: str | None = None
    note: str | None = Field(default=None, max_length=200)

    @field_validator("expiry_date")
    @classmethod
    def _exp(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        try:
            datetime.fromisoformat(v)
        except ValueError:
            raise ValueError("Expiry date must be YYYY-MM-DD.")
        return v


class AdjustStockRequest(CamelBase):
    barcode: str = Field(min_length=6, max_length=32)
    delta: int = Field(ge=-100000, le=100000)
    note: str | None = Field(default=None, max_length=200)


class InventoryRow(CamelBase):
    product_id: str
    barcode: str
    name: str
    brand: str
    category: str
    price_paise: int
    mrp_paise: int
    stock_qty: int
    low_stock_threshold: int
    units_sold: int
    revenue_paise: int
    is_low: bool
    weight_g: int = 0
    batch_no: str | None = None
    manufactured_date: str | None = None
    expiry_date: str | None = None


class InventoryOut(CamelBase):
    branch_id: str
    branch_name: str
    items: list[InventoryRow]
    total_skus: int
    total_stock: int
    low_stock_count: int


class ExitVerifyRequest(CamelBase):
    code: str = Field(min_length=10, max_length=600)


class ExitVerifyOut(CamelBase):
    valid: bool
    message: str
    order_no: str | None = None
    bill_no: str | None = None
    total_paise: int | None = None
    item_count: int | None = None
    total_qty: int | None = None
    paid_via: str | None = None
    customer_name: str | None = None
    items: list[dict] = []
    used_at: datetime | None = None


class CashConfirmRequest(CamelBase):
    order_no: str | None = Field(default=None, min_length=4, max_length=32)
    bill_no: str | None = Field(default=None, min_length=4, max_length=32)
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one_of_them(self):
        if not (self.order_no or self.bill_no):
            raise ValueError("Give the order number or the bill number.")
        return self


class CashLookupOut(CamelBase):
    """What the cashier sees after scanning/typing the customer's bill."""
    order_id: str
    order_no: str
    status: str
    bill_no: str | None = None
    customer_name: str
    customer_phone: str | None = None
    items: list[dict] = []
    item_count: int = 0
    total_qty: int = 0
    subtotal_paise: int = 0
    discount_total_paise: int = 0
    gst_total_paise: int = 0
    total_paise: int = 0
    paid_at: datetime | None = None


class ExitHistoryRow(CamelBase):
    order_no: str
    bill_no: str | None = None
    customer_name: str | None = None
    item_count: int = 0
    total_paise: int = 0
    paid_via: str | None = None
    used_at: datetime | None = None


class CashConfirmOut(CamelBase):
    order_no: str
    status: str
    bill_no: str | None
    exit_code: str | None
    message: str


class TopSeller(CamelBase):
    product_id: str
    name: str
    barcode: str
    units_sold: int
    revenue_paise: int
    discount_paise: int


class SalesReport(CamelBase):
    branch_id: str | None = None
    branch_name: str
    from_date: str
    to_date: str
    orders_count: int
    items_count: int
    gross_paise: int
    discount_paise: int
    gst_paise: int
    net_paise: int
    top_sellers: list[TopSeller]
