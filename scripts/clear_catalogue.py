"""Clear the product catalogue while keeping stores, staff and order history.

Order lines keep their own name/barcode/price snapshot, so historic bills stay
printable after the products they referenced are gone.

Run against a stopped server:
    .venv\\Scripts\\python.exe scripts\\clear_catalogue.py
"""
from __future__ import annotations

import pathlib
import sqlite3
import sys

DB = pathlib.Path(__file__).resolve().parents[1] / "scan2go.db"

# children first: every one of these cascades off products anyway once the
# foreign keys are enforced, but doing it explicitly keeps this script honest.
DEPENDENTS = [
    ("cart_items", "product_id"),
    ("branch_products", "product_id"),
    ("offer_products", "product_id"),
    ("stock_movements", "product_id"),
]


def migrate(conn: sqlite3.Connection) -> None:
    """Make order_items.product_id nullable and switch it to SET NULL.

    SQLite cannot alter a column in place, and create_all() will not change an
    existing table, so the column is rebuilt by hand.
    """
    cols = {r[1]: r for r in conn.execute("PRAGMA table_info(order_items)")}
    info = cols.get("product_id")
    if info is None:
        raise SystemExit("order_items.product_id is missing, aborting")
    notnull = bool(info[3])
    if not notnull:
        print("order_items.product_id already nullable, no migration needed")
        return

    ddl = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='order_items'"
    ).fetchone()[0]
    if "ON DELETE RESTRICT" not in ddl:
        print("order_items.product_id nullable but FK action unexpected, leaving as is")
        return

    print("migrating order_items.product_id -> nullable, ON DELETE SET NULL")
    new_ddl = ddl.replace(
        "product_id VARCHAR(36) NOT NULL", "product_id VARCHAR(36)"
    ).replace(
        'FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT',
        'FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL',
    )
    if new_ddl == ddl:
        raise SystemExit("could not rewrite the order_items DDL, aborting")

    conn.execute("PRAGMA foreign_keys=off")
    conn.execute("ALTER TABLE order_items RENAME TO order_items_old")
    conn.execute(new_ddl)
    old_cols = [r[1] for r in conn.execute("PRAGMA table_info(order_items_old)")]
    new_cols = [r[1] for r in conn.execute("PRAGMA table_info(order_items)")]
    if old_cols != new_cols:
        conn.execute("ALTER TABLE order_items RENAME TO order_items_new")
        conn.execute("ALTER TABLE order_items_old RENAME TO order_items")
        conn.execute(new_ddl)
        shared = [c for c in old_cols if c in new_cols]
        conn.execute(
            f"INSERT INTO order_items ({', '.join(shared)}) "
            f"SELECT {', '.join(shared)} FROM order_items_new"
        )
        conn.execute("DROP TABLE order_items_new")
    else:
        shared = ", ".join(old_cols)
        conn.execute(f"INSERT INTO order_items ({shared}) SELECT {shared} FROM order_items_old")
    conn.execute("DROP TABLE order_items_old")
    # rebuild the index that came with the original table
    conn.execute("CREATE INDEX IF NOT EXISTS ix_order_items_product_id ON order_items (product_id)")
    conn.execute("PRAGMA foreign_keys=on")
    print("migration done")


def main() -> int:
    if not DB.is_file():
        print("no database at", DB)
        return 1

    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys=on")
    try:
        migrate(conn)
        conn.commit()

        print("\ncounts before:")
        for t in ("products", "branch_products", "offer_products", "cart_items", "stock_movements", "orders", "order_items"):
            n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:<18} {n:>7,}")

        print("\ndeleting product data")
        for table, col in DEPENDENTS:
            cur = conn.execute(f"DELETE FROM {table} WHERE {col} IS NOT NULL")
            print(f"  {table:<18} removed {cur.rowcount:>7,}")

        # orders survive: the link is dropped, the snapshot on the line remains
        cur = conn.execute("UPDATE order_items SET product_id = NULL WHERE product_id IS NOT NULL")
        print(f"  order_items        unlinked {cur.rowcount:>7,}")

        # offers survive as campaigns but with no products attached
        cur = conn.execute("DELETE FROM products")
        print(f"  products           removed {cur.rowcount:>7,}")

        conn.commit()

        print("\ncounts after:")
        for t in ("products", "branch_products", "offer_products", "cart_items", "stock_movements", "orders", "order_items", "stores", "branches", "users"):
            n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:<18} {n:>7,}")

        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
        print("\nforeign_key_check:", "clean" if not broken else f"{len(broken)} violations")

        leftover = conn.execute(
            "SELECT COUNT(*) FROM order_items WHERE name IS NULL OR name = ''"
        ).fetchone()[0]
        print("order items missing a name:", leftover)
        conn.execute("VACUUM")
        print("vacuumed")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())