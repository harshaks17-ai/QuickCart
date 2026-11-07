from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utcnow
from app.models.enums import StockReason


class Store(Base, TimestampMixin):
    """A supermarket brand. One operator owns many of them."""

    __tablename__ = "stores"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    logo_text: Mapped[str] = mapped_column(String(4), nullable=False, default="S2G")
    tagline: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    accent: Mapped[str] = mapped_column(String(9), nullable=False, default="#FF5A1F")
    ink: Mapped[str] = mapped_column(String(9), nullable=False, default="#14181F")
    emblem: Mapped[str] = mapped_column(String(16), nullable=False, default="lens")
    logo_url: Mapped[str | None] = mapped_column(String(400))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    branches = relationship("Branch", back_populates="store", cascade="all, delete-orphan")
    products = relationship("Product", back_populates="supermarket", cascade="all, delete-orphan")


class Branch(Base, TimestampMixin):
    __tablename__ = "branches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    store_id: Mapped[str] = mapped_column(String(36), ForeignKey("stores.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False, default="")
    city: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    pincode: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    gstin: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    counter_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    store = relationship("Store", back_populates="branches")
    staff = relationship("User", back_populates="branch")
    branch_products = relationship("BranchProduct", back_populates="branch", cascade="all, delete-orphan")


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    supermarket_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stores.id", ondelete="CASCADE"), index=True
    )
    barcode: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    brand: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="General", index=True)
    hsn_code: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    gst_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="pc")
    mrp_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    weight_g: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    image_hue: Mapped[int] = mapped_column(Integer, nullable=False, default=265)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    supermarket = relationship("Store", back_populates="products")
    branch_products = relationship("BranchProduct", back_populates="product", cascade="all, delete-orphan")


class BranchProduct(Base, TimestampMixin):
    __tablename__ = "branch_products"
    __table_args__ = (UniqueConstraint("branch_id", "product_id", name="uq_branch_product"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    branch_id: Mapped[str] = mapped_column(String(36), ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id", ondelete="CASCADE"), index=True)
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stock_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    low_stock_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    batch_no: Mapped[str | None] = mapped_column(String(40))
    expiry_date: Mapped[datetime | None] = mapped_column(DateTime)
    manufactured_date: Mapped[datetime | None] = mapped_column(DateTime)

    branch = relationship("Branch", back_populates="branch_products")
    product = relationship("Product", back_populates="branch_products")


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    branch_id: Mapped[str] = mapped_column(String(36), ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reason: Mapped[StockReason] = mapped_column(Enum(StockReason, native_enum=False, length=16), nullable=False)
    ref_order_id: Mapped[str | None] = mapped_column(String(36))
    note: Mapped[str | None] = mapped_column(String(255))
    actor_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)