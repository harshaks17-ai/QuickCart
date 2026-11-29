"""Populate the product catalogue of an existing database.

`app.seed` intentionally ships with an EMPTY catalogue (see its docstring), and it
returns early once any store exists - so on an already-seeded database running
`python -m app.seed` will never add products, and scanning finds nothing.

This script fills in the missing catalogue on a database that already has the
store network:

    python -m scripts.load_catalogue            # report what is missing
    python -m scripts.load_catalogue --apply    # actually write it

It is safe to re-run: existing products, stock and offers are left alone and only
the gaps are filled. Offers that exist but point at no products (created before
the catalogue existed) are repaired rather than duplicated.

Barcode rules are reused from app.seed so that the printable sheet at
/barcodes.html and this catalogue always agree.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# allow `python -m scripts.load_catalogue` from the project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.catalog import Branch, BranchProduct, Product, Store  # noqa: E402
from app.models.offer import Offer, OfferProduct  # noqa: E402
from app.seed import (  # noqa: E402
    BRANCHES,
    CATALOGUE,
    SUPERMARKETS,
    barcode_for,
)

log = logging.getLogger("scan2go.catalogue")

PRODUCTS_PER_STORE = 23


def store_branches(db: Session, store_id: str) -> list[Branch]:
    return list(
        db.scalars(select(Branch).where(Branch.store_id == store_id).order_by(Branch.name)).all()
    )


def add_products(db: Session, store: Store, branches: list[Branch], brand_index: int, factor: float) -> int:
    """Create this store's products and stock them across its branches."""
    code = store.code
    existing = set(
        db.scalars(select(Product.barcode).where(Product.supermarket_id == store.id)).all()
    )

    slice_start = (brand_index * 5) % len(CATALOGUE)
    picks = [CATALOGUE[(slice_start + i) % len(CATALOGUE)] for i in range(PRODUCTS_PER_STORE)]

    made = 0
    catalogue: dict[tuple[str, str], Product] = {}

    for p_index, (pname, brand, category, hsn, gst, unit, mrp, hue) in enumerate(picks):
        barcode = barcode_for(p_index, brand_index)
        if barcode in existing:
            continue  # already loaded by a previous run

        price = max(100, int(mrp * factor))
        if p_index % 6 == 0:
            price = max(100, int(price * 0.94))

        product = Product(
            supermarket_id=store.id,
            barcode=barcode,
            name=pname,
            brand=brand,
            category=category,
            hsn_code=hsn,
            gst_percent=gst,
            unit=unit,
            mrp_paise=price,
            image_hue=hue,
            is_active=True,
        )
        db.add(product)
        db.flush()
        catalogue[(code, pname)] = product
        made += 1

        for b_index, branch in enumerate(branches):
            # autoflush is off, so a BranchProduct added earlier in this same
            # transaction would not be visible to this check
            stocked = any(
                bp.branch_id == branch.id for bp in product.branch_products
            ) or (
                db.scalar(
                    select(BranchProduct.id).where(
                        BranchProduct.branch_id == branch.id, BranchProduct.product_id == product.id
                    )
                )
                is not None
            )
            if stocked:
                continue
            db.add(
                BranchProduct(
                    branch_id=branch.id,
                    product_id=product.id,
                    price_paise=price,
                    stock_qty=25 + ((p_index * 7 + b_index * 11) % 70),
                    low_stock_threshold=6,
                    batch_no=f"B{brand_index}{b_index + 1}{p_index % 9}",
                )
            )

    db.flush()
    if made:
        log.info("%s: added %d products", store.name, made)
    return made


def offer_plan() -> list[tuple[str, str, str, dict, list[str]]]:
    """(name, description, offer_type value, kwargs, product names) - mirrors app.seed."""
    return [
        ("Dairy Fresh Saver", "5% off every dairy item", "percent",
         dict(discount_percent=5, priority=10, is_stackable=False),
         ["Amul Taaza Toned Milk 500 ml", "Amul Butter 100 g", "Farm Eggs - Tray of 30"]),
        ("Snack Attack Combo", "Soft drink 750 ml + snack at Rs.55", "combo",
         dict(combo_price_paise=5500, priority=5, is_stackable=False),
         ["Sprite 750 ml", "Coca Cola 750 ml", "Lays Classic Salted 52 g"]),
        ("Biscuit Bonanza", "Buy 3 biscuit packs, get 1 free", "buy_x_get_y",
         dict(buy_qty=3, get_qty=1, priority=20, is_stackable=False),
         ["Britannia Good Day Cashew 600 g", "Parle-G Gold 250 g", "Kit Kat 4-finger 24 g"]),
        ("Monthly Essentials", "Flat Rs.40 off on staples", "flat",
         dict(discount_paise=4000, priority=30, is_stackable=True),
         ["Tata Salt Iodised 1 kg", "Fortune Sunflower Oil 1 L", "Basmati Rice Premium 5 kg",
          "Toor Dal Premium 1 kg"]),
    ]


def link_offers(db: Session) -> tuple[int, int]:
    """Attach products to offers. Returns (offers_created, links_created).

    `app.seed` writes one offer per store under the same name, all global
    (branch_id=None). Matching by name alone would funnel every store's products
    into a single offer and leave the rest orphaned, so each store is given its
    own offer instance.
    """
    from datetime import datetime, timedelta

    from app.models.enums import OfferType

    created = 0
    linked = 0

    for store in db.scalars(select(Store)).all():
        products = list(db.scalars(select(Product).where(Product.supermarket_id == store.id)).all())
        if not products:
            continue
        by_name = {p.name: p for p in products}

        for title, desc, otype, extra, names in offer_plan():
            ids = [by_name[n].id for n in names if n in by_name]
            if len(ids) < 2:
                continue

            store_product_ids = set(db.scalars(
                select(OfferProduct.product_id)
                .join(Offer, OfferProduct.offer_id == Offer.id)
                .join(Product, OfferProduct.product_id == Product.id)
                .where(Offer.name == title, Product.supermarket_id == store.id)
            ).all())

            # Reuse this store's existing instance of the offer when there is one - that is
            # what makes a re-run idempotent. Otherwise prefer a completely unused
            # instance, and only then create a new one.
            same_store: list[Offer] = []
            unused: list[Offer] = []
            for candidate in db.scalars(select(Offer).where(Offer.name == title)).all():
                have = set(db.scalars(
                    select(OfferProduct.product_id).where(OfferProduct.offer_id == candidate.id)
                ).all())
                if have & store_product_ids:
                    same_store.append(candidate)
                elif not have:
                    unused.append(candidate)

            offer = (same_store or unused or [None])[0]

            if offer is None:
                offer = Offer(
                    name=title,
                    description=desc,
                    offer_type=OfferType(otype),
                    branch_id=None,
                    is_active=True,
                    valid_from=datetime.utcnow() - timedelta(days=1),
                    **extra,
                )
                db.add(offer)
                db.flush()
                created += 1

            have = set(
                db.scalars(select(OfferProduct.product_id).where(OfferProduct.offer_id == offer.id)).all()
            )
            # rows added for this offer earlier in the same transaction are not
            # flushed yet, so fold them in by hand
            have |= {op.product_id for op in offer.products}
            for pid in ids:
                if pid in have:
                    continue
                db.add(OfferProduct(offer_id=offer.id, product_id=pid))
                have.add(pid)
                linked += 1

            # SessionLocal sets autoflush=False, so the new rows must be flushed
            # before the next store looks for an unused offer instance.
            db.flush()

    db.flush()
    return created, linked


def report(db: Session) -> dict:
    def count(model) -> int:
        return db.scalar(select(func.count()).select_from(model)) or 0

    stores = db.scalar(select(func.count()).select_from(Store)) or 0
    empty = []
    for store in db.scalars(select(Store)).all():
        n = db.scalar(
            select(func.count()).select_from(Product).where(Product.supermarket_id == store.id)
        ) or 0
        if n == 0:
            empty.append(store.code)

    orphan_offers = 0
    for offer in db.scalars(select(Offer)).all():
        n = db.scalar(
            select(func.count()).select_from(OfferProduct).where(OfferProduct.offer_id == offer.id)
        ) or 0
        if n == 0:
            orphan_offers += 1

    return {
        "stores": stores,
        "branches": count(Branch),
        "products": count(Product),
        "branch_products": count(BranchProduct),
        "offers": count(Offer),
        "offer_links": count(OfferProduct),
        "stores_without_products": empty,
        "offers_without_products": orphan_offers,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Load the product catalogue into an existing database.")
    ap.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    db = SessionLocal()
    try:
        before = report(db)
        print("BEFORE")
        for k, v in before.items():
            print(f"  {k:26} {v}")

        if before["stores"] == 0:
            print("\nNo stores found. Run `python -m app.seed` first to create the store network.")
            return 1

        if not args.apply:
            todo = len(before["stores_without_products"])
            print(f"\nDry run. {todo} store(s) have no products, "
                  f"{before['offers_without_products']} offer(s) have no products linked.")
            print("Re-run with --apply to populate the catalogue.")
            return 0

        total_products = 0
        for brand_index, (_name, code, *_rest) in enumerate(SUPERMARKETS, start=1):
            store = db.scalars(select(Store).where(Store.code == code)).first()
            if store is None:
                log.warning("store %s missing, skipping", code)
                continue
            factor = _rest[-1]
            branches = store_branches(db, store.id)
            total_products += add_products(db, store, branches, brand_index, factor)

        offers_created, links_created = link_offers(db)
        db.commit()

        after = report(db)
        print("\nAPPLIED")
        print(f"  products created           {total_products}")
        print(f"  offers created            {offers_created}")
        print(f"  offer links created       {links_created}")
        print("\nAFTER")
        for k, v in after.items():
            print(f"  {k:26} {v}")

        if after["products"] and not after["stores_without_products"]:
            print("\nCatalogue loaded. Restart the server, then regenerate /barcodes.html:")
            print("  python -m scripts.make_barcode_sheet")
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())