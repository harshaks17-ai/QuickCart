from __future__ import annotations

import re
from datetime import datetime
from typing import Sequence

from pymongo.database import Database

from app.models.catalog import Branch, BranchProduct, Product, Store
from app.models.offer import Offer
from app.services.pricing import OfferSpec


def offer_to_spec(offer: Offer) -> OfferSpec:
    ids = frozenset(offer.product_ids or [])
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


def load_offers_for_branch(db: Database, branch_id: str, now: datetime | None = None) -> list[OfferSpec]:
    """Live offers that actually apply at this branch: right scope, right brand."""
    now = now or datetime.utcnow()
    rows = list(
        Offer.objects(is_active=True, branch_id__in=[None, branch_id]).order_by("priority", "name")
    )
    specs = [offer_to_spec(o) for o in rows]
    specs = [s for s in specs if s.is_live(now)]

    branch = Branch.objects(id=branch_id).first()
    if branch is None or not specs:
        return specs

    all_ids = {pid for s in specs for pid in s.product_ids}
    if not all_ids:
        return []
    owned = {
        p.id
        for p in Product.objects(supermarket_id=branch.store_id, id__in=list(all_ids)).only("id")
    }
    return [s for s in specs if s.product_ids & owned]


def offers_for_products(db: Database, branch_id: str, product_ids: Sequence[str]) -> list[OfferSpec]:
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


def get_product_by_barcode(db: Database, barcode: str) -> Product | None:
    return Product.objects(barcode=barcode.strip(), is_active=True).first()


def get_branch_product(db: Database, branch_id: str, product_id: str) -> BranchProduct | None:
    return BranchProduct.objects(branch_id=branch_id, product_id=product_id).first()


def list_active_branches(db: Database) -> list[Branch]:
    stores = {s.id: s for s in Store.objects(is_active=True).only("id", "name")}
    branches = [b for b in Branch.objects(is_active=True) if b.store_id in stores]
    branches.sort(key=lambda b: (stores[b.store_id].name, b.name))
    return branches


def search_products(
    db: Database, branch_id: str, query: str, limit: int = 20
) -> list[tuple[BranchProduct, Product]]:
    q = query.strip()
    rows = BranchProduct.objects(branch_id=branch_id, stock_qty__gt=0)
    stock_by_product = {bp.product_id: bp for bp in rows}
    if not stock_by_product:
        return []

    prods = Product.objects(is_active=True, id__in=list(stock_by_product.keys()))
    if q:
        pattern = re.compile(re.escape(q), re.IGNORECASE)
        prods = prods.filter(
            __raw__={"$or": [{"name": pattern}, {"brand": pattern}, {"barcode": q}]}
        )
    ordered = prods.order_by("name")
    out: list[tuple[BranchProduct, Product]] = []
    for p in ordered:
        bp = stock_by_product.get(p.id)
        if bp is not None:
            out.append((bp, p))
        if len(out) >= limit:
            break
    return out


def offer_products(db: Database, offer_id: str) -> list[str]:
    offer = Offer.objects(id=offer_id).only("product_ids").first()
    return list(offer.product_ids) if offer else []
