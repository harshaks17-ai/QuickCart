from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import OfferType


class Offer(Base, TimestampMixin):
    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    offer_type: Mapped[OfferType] = mapped_column(
        Enum(OfferType, native_enum=False, length=20), nullable=False
    )
    branch_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("branches.id", ondelete="CASCADE"), index=True)
    discount_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discount_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    buy_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    get_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    combo_price_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_stackable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_discount_paise: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime)

    products = relationship(
        "OfferProduct", back_populates="offer", cascade="all, delete-orphan", lazy="selectin"
    )


class OfferProduct(Base):
    __tablename__ = "offer_products"
    __table_args__ = (UniqueConstraint("offer_id", "product_id", name="uq_offer_product"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(String(36), ForeignKey("products.id", ondelete="CASCADE"), index=True)

    offer = relationship("Offer", back_populates="products")
    product = relationship("Product")