from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    CUSTOMER = "customer"
    STORE = "store"
    ADMIN = "admin"
    GATE = "gate"        # exit-gate verification only
    CASHIER = "cashier"  # cash-counter confirmations only


class CartStatus(str, enum.Enum):
    ACTIVE = "active"
    CONVERTED = "converted"
    ABANDONED = "abandoned"


class OrderStatus(str, enum.Enum):
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    CASH_PENDING = "cash_pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class PaymentMode(str, enum.Enum):
    ONLINE = "online"
    CASH = "cash"


class PaymentStatus(str, enum.Enum):
    CREATED = "created"
    ATTEMPTED = "attempted"
    VERIFIED = "verified"
    FAILED = "failed"


class OfferType(str, enum.Enum):
    PERCENT = "percent"
    FLAT = "flat"
    BUY_X_GET_Y = "buy_x_get_y"
    COMBO = "combo"


class ExitTokenStatus(str, enum.Enum):
    ACTIVE = "active"
    USED = "used"
    EXPIRED = "expired"
    REVOKED = "revoked"


class StockReason(str, enum.Enum):
    RESTOCK = "restock"
    SALE = "sale"
    ADJUSTMENT = "adjustment"