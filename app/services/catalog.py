from __future__ import annotations

from datetime import datetime
from typing import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.catalog import Branch, BranchProduct, Product, Store
from app.models.offer import Offer, OfferProduct
from app.services.pricing import OfferSpec


def offer_to_spec(offer: Offer) -> OfferSpec:
    ids = frozenset(op.product_id for op in (offer.products or []))
    return OfferSpec(
        id=offer.id,
        name=offer.name,
        offer_type=offer.offer_type,
        product_ids=ids,
        discount_percent=offer.discount_percent,
        discount_paise=offer.discount_paise,
        buy_qty=offer.buy_qty,
        get_qty=offer.get_qty,
        combo_price_paise=offer.combo_price_paise,
        priority=offer.priority,
        is_stackable=offer.is_stackable,
        max_discount_paise=offer.max_discount_paise,
        is_active=offer.is_active,
        valid_from=offer.valid_from,
        valid_to=offer.valid_to,
    )


def load_offers_for_branch(db: Session, branch_id: str, now: datetime | None = None) -> list[OfferSpec]:
    """Live offers that actually apply at this branch: right scope, right brand."""
    now = now or datetime.utcnow()
    rows = db.scalars(
        select(Offer)
        .where(Offer.is_active.is_(True))
        .where(or_(Offer.branch_id.is_(None), Offer.branch_id == branch_id))
        .order_by(Offer.priority, Offer.name)
    ).all()
    specs = [offer_to_spec(o) for o in rows]
    specs = [s for s in specs if s.is_live(now)]

    branch = db.get(Branch, branch_id)
    if branch is None or not specs:
        return specs

    all_ids = {pid for s in specs for pid in s.product_ids}
    if not all_ids:
        return []
    owned = set(
        db.scalars(
            select(Product.id).where(Product.supermarket_id == branch.store_id, Product.id.in_(all_ids))
        ).all()
    )
    return [s for s in specs if s.product_ids & owned]


def offers_for_products(db: Session, branch_id: str, product_ids: Sequence[str]) -> list[OfferSpec]:
    specs = load_offers_for_branch(db, branch_id)
    wanted = set(product_ids)
    return [s for s in specs if s.product_ids & wanted]


def describe_offer(spec: OfferSpec) -> str:
    if spec.offer_type.value == "percent":
        return f"{spec.discount_percent}% OFF"
    if spec.offer_type.value == "flat":
        return f"FLAT Rs.{spec.discount_paise / 100:.0f} OFF"
    if spec.offer_type.value == "buy_x_get_y":
        return f"BUY {spec.buy_qty} GET {spec.get_qty} FREE"
    return f"COMBO Rs.{spec.combo_price_paise / 100:.0f}"


def get_product_by_barcode(db: Session, barcode: str) -> Product | None:
    return db.scalars(
        select(Product).where(Product.barcode == barcode.strip(), Product.is_active.is_(True))
    ).first()


def get_branch_product(db: Session, branch_id: str, product_id: str) -> BranchProduct | None:
    return db.scalars(
        select(BranchProduct).where(
            BranchProduct.branch_id == branch_id, BranchProduct.product_id == product_id
        )
    ).first()


def list_active_branches(db: Session) -> list[Branch]:
    return list(
        db.scalars(
            select(Branch)
            .join(Store, Branch.store_id == Store.id)
            .where(Branch.is_active.is_(True), Store.is_active.is_(True))
            .order_by(Store.name, Branch.name)
        ).all()
    )


def search_products(db: Session, branch_id: str, query: str, limit: int = 20) -> list[tuple[BranchProduct, Product]]:
    q = query.strip()
    stmt = (
        select(BranchProduct, Product)
        .join(Product, BranchProduct.product_id == Product.id)
        .where(
            BranchProduct.branch_id == branch_id,
            Product.is_active.is_(True),
            BranchProduct.stock_qty > 0,
        )
        .order_by(Product.name)
        .limit(limit)
    )
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Product.name).like(like),
                func.lower(Product.brand).like(like),
                Product.barcode.like(q),
            )
        )
    return list(db.execute(stmt).all())


def offer_products(db: Session, offer_id: str) -> list[str]:
    return list(
        db.scalars(select(OfferProduct.product_id).where(OfferProduct.offer_id == offer_id)).all()
    )