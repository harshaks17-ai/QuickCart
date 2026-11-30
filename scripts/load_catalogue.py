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

from pymongo.database import Database

# allow `python -m scripts.load_catalogue` from the project root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import connect_db  # noqa: E402
from app.models.catalog import Branch, BranchProduct, Product, Store  # noqa: E402
from app.models.offer import Offer  # noqa: E402
from app.seed import (  # noqa: E402
    BRANCHES,
    CATALOGUE,
    SUPERMARKETS,
    barcode_for,
)

log = logging.getLogger("scan2go.catalogue")

PRODUCTS_PER_STORE = 23


def store_branches(db: Database, store_id: str) -> list[Branch]:
    return list(Branch.objects(store_id=store_id).order_by("name"))


def add_products(db: Database, store: Store, branches: list[Branch], brand_index: int, factor: float) -> int:
    """Create this store's products and stock them across its branches."""
    code = store.code
    existing = {p.barcode for p in Product.objects(supermarket_id=store.id).only("barcode")}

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
        product.save()
        catalogue[(code, pname)] = product
        made += 1

        for b_index, branch in enumerate(branches):
            stocked = (
                BranchProduct.objects(
                    branch_id=branch.id, product_id=product.id
                ).first()
                is not None
            )
            if stocked:
                continue
            BranchProduct(
                branch_id=branch.id,
                product_id=product.id,
                price_paise=price,
                stock_qty=25 + ((p_index * 7 + b_index * 11) % 70),
                low_stock_threshold=6,
                batch_no=f"B{brand_index}{b_index + 1}{p_index % 9}",
            ).save()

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


def link_offers(db: Database) -> tuple[int, int]:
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

    for store in Store.objects:
        products = list(Product.objects(supermarket_id=store.id))
        if not products:
            continue
        by_name = {p.name: p for p in products}
        store_pids = {p.id for p in products}

        for title, desc, otype, extra, names in offer_plan():
            ids = [by_name[n].id for n in names if n in by_name]
            if len(ids) < 2:
                continue

            # Reuse this store's existing instance of the offer when there is one - that is
            # what makes a re-run idempotent. Otherwise prefer a completely unused
            # instance, and only then create a new one.
            same_store: list[Offer] = []
            unused: list[Offer] = []
            for candidate in Offer.objects(name=title):
                have = set(candidate.product_ids)
                if have & store_pids:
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
                    product_ids=[],
                    **extra,
                )
                offer.save()
                created += 1

            have = set(offer.product_ids)
            missing = [pid for pid in ids if pid not in have]
            if missing:
                offer.product_ids = list(offer.product_ids) + missing
                offer.save()
                linked += len(missing)

    return created, linked


def report(db: Database) -> dict:
    stores = Store.objects.count()
    empty = []
    for store in Store.objects:
        n = Product.objects(supermarket_id=store.id).count()
        if n == 0:
            empty.append(store.code)

    offers = list(Offer.objects.only("product_ids"))
    offer_links = sum(len(o.product_ids) for o in offers)
    orphan_offers = sum(1 for o in offers if not o.product_ids)

    return {
        "stores": stores,
        "branches": Branch.objects.count(),
        "products": Product.objects.count(),
        "branch_products": BranchProduct.objects.count(),
        "offers": len(offers),
        "offer_links": offer_links,
        "stores_without_products": empty,
        "offers_without_products": orphan_offers,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Load the product catalogue into an existing database.")
    ap.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    db = connect_db()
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
        store = Store.objects(code=code).first()
        if store is None:
            log.warning("store %s missing, skipping", code)
            continue
        factor = _rest[-1]
        branches = store_branches(db, store.id)
        total_products += add_products(db, store, branches, brand_index, factor)

    offers_created, links_created = link_offers(db)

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


if __name__ == "__main__":
    raise SystemExit(main())
