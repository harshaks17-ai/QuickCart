"""Clear the product catalogue while keeping stores, staff and order history.

Order lines keep their own name/barcode/price snapshot, so historic bills stay
printable after the products they referenced are gone.

Run against a stopped server:
    .venv\\Scripts\\python.exe scripts\\clear_catalogue.py
"""
from __future__ import annotations

import sys

from app.db.session import connect_db
from app.models.cart import Cart
from app.models.catalog import BranchProduct, Product, StockMovement, Store
from app.models.offer import Offer
from app.models.order import Order
from app.models.user import User


def main() -> int:
    connect_db()

    def counts() -> dict[str, int]:
        order_lines = Order._get_collection().aggregate(
            [{"$project": {"n": {"$size": {"$ifNull": ["$items", []]}}}}, {"$sum": "$n"}]
        )
        lines = next(iter(order_lines), 0) or 0
        cart_lines = Cart._get_collection().aggregate(
            [{"$project": {"n": {"$size": {"$ifNull": ["$items", []]}}}}, {"$sum": "$n"}]
        )
        return {
            "products": Product.objects.count(),
            "branch_products": BranchProduct.objects.count(),
            "offers": Offer.objects.count(),
            "stock_movements": StockMovement.objects.count(),
            "orders": Order.objects.count(),
            "order_items": int(lines),
            "cart_items": int(next(iter(cart_lines), 0) or 0),
            "stores": Store.objects.count(),
            "users": User.objects.count(),
        }

    print("\ncounts before:")
    for t, n in counts().items():
        print(f"  {t:<18} {n:>7,}")

    print("\ndeleting product data")
    removed = BranchProduct.objects.delete()
    print(f"  {'branch_products':<18} removed {removed:>7,}")
    removed = StockMovement.objects.delete()
    print(f"  {'stock_movements':<18} removed {removed:>7,}")

    # carts keep running totals but lose their line snapshots' links
    result = Cart.objects(__raw__={"items.0": {"$exists": True}}).update(set__items=[])
    print(f"  {'cart_items':<18} removed {int(result or 0):>7,} carts")

    # offers survive as campaigns but with no products attached
    result = Offer.objects(__raw__={"product_ids.0": {"$exists": True}}).update(set__product_ids=[])
    print(f"  {'offer links':<18} cleared {int(result or 0):>7,} offers")

    # orders survive: the product link is dropped, the snapshot on the line remains
    raw = Order._get_collection().update_many(
        {"items.product_id": {"$ne": None}}, {"$unset": {"items.product_id": ""}}
    )
    print(f"  {'order_items':<18} unlinked {raw.modified_count:>7,}")

    removed = Product.objects.delete()
    print(f"  {'products':<18} removed {removed:>7,}")

    print("\ncounts after:")
    for t, n in counts().items():
        print(f"  {t:<18} {n:>7,}")

    leftover = Order._get_collection().count_documents(
        {"items": {"$elemMatch": {"name": {"$in": [None, ""]}}}}
    )
    print("\norder items missing a name:", leftover)
    return 0


if __name__ == "__main__":
    sys.exit(main())
