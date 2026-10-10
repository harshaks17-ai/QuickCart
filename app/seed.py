"""Seed: 1 store / 2 branches / 30 real EAN-13 products / offers / 3 accounts."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.catalog import Branch, BranchProduct, Product, Store
from app.models.enums import OfferType, UserRole
from app.models.offer import Offer, OfferProduct
from app.models.user import User

log = logging.getLogger("scan2go.seed")

# barcode, name, brand, category, hsn, gst%, unit, mrp paise
CATALOGUE: list[tuple[str, str, str, str, str, int, str, int]] = [
    ("8901234567890", "Amul Taaza Toned Milk 500 ml", "Amul", "Dairy", "0401", 5, "pc", 2800),
    ("8901491101815", "Amul Butter 100 g", "Amul", "Dairy", "0405", 12, "pc", 5800),
    ("8901030701247", "Britannia Good Day Cashew 600 g", "Britannia", "Bakery", "1905", 18, "pc", 12000),
    ("8901058852578", "Maggi 2-Minute Noodles 70 g", "Nestle", "Instant Food", "1902", 12, "pc", 1400),
    ("8901058000206", "Nestle Nescafe Classic 100 g", "Nestle", "Beverages", "0901", 18, "pc", 34900),
    ("8901030634014", "Tata Salt Iodised 1 kg", "Tata", "Staples", "2501", 5, "pc", 2800),
    ("8901030519875", "Tata Sampann Toor Dal 1 kg", "Tata", "Staples", "0904", 0, "pc", 18500),
    ("8901725100018", "Fortune Sunflower Oil 1 L", "Fortune", "Staples", "1511", 5, "pc", 16500),
    ("8901491201451", "Surf Excel Matic 2 L", "Surf", "Home Care", "3402", 18, "pc", 39500),
    ("8901030701452", "Himgangee??? placeholder", "", "", "", 0, "pc", 0),
    ("8901491301232", "Vim Dishwash Gel 750 ml", "Vim", "Home Care", "3402", 18, "pc", 15500),
    ("8901058853011", "Red Label Tea 250 g", "Brooke Bond", "Beverages", "0902", 5, "pc", 16500),
    ("8901491309874", "Colgate Strong Teeth 200 g", "Colgate", "Personal Care", "3306", 18, "pc", 9800),
    ("8901138511176", "Dove Beauty Bar 100 g x3", "Dove", "Personal Care", "3401", 18, "pc", 21900),
    ("8901030561016", "Head & Shoulders Shampoo 340 ml", "H&S", "Personal Care", "3305", 18, "pc", 39900),
    ("8901030698667", "Gillette Mach3 Cartridge 4s", "Gillette", "Personal Care", "8210", 18, "pc", 89900),
    ("8901491105102", "Lays Classic Salted 52 g x4", "Lay's", "Snacks", "2006", 12, "pc", 6000),
    ("8901058859304", "Haldiram Aloo Bhujia 400 g", "Haldiram", "Snacks", "2106", 12, "pc", 11000),
    ("8901725920011", "Parle-G Gold 250 g", "Parle", "Bakery", "1905", 5, "pc", 1000),
    ("8901491012345", "Real Mixed Fruit Juice 1 L", "Real", "Beverages", "2009", 12, "pc", 17900),
    ("8901030623409", "Kraft Milk Chocolate 500 g", "Kraft", "Confectionery", "1801", 18, "pc", 24900),
    ("8901063093116", "Sprite 750 ml", "Coca Cola", "Beverages", "2202", 28, "pc", 4000),
    ("8901063033232", "Coca Cola 750 ml", "Coca Cola", "Beverages", "2202", 28, "pc", 4000),
    ("8901491109871", "Farm Eggs - Tray of 30", "Local Farm", "Dairy", "0402", 0, "pc", 21000),
    ("8901030705105", "Onion - 1 kg", "Local Farm", "Produce", "0701", 0, "kg", 4000),
    ("8901030705112", "Tomato - 1 kg", "Local Farm", "Produce", "0702", 0, "kg", 5500),
    ("8901030705129", "Potato - 2 kg", "Local Farm", "Produce", "0701", 0, "kg", 6000),
    ("8901491509871", "Basmati Rice Premium 5 kg", "India Gate", "Staples", "1006", 5, "pc", 74900),
    ("8901491509888", "Toor Dal Premium 1 kg", "India Gate", "Staples", "0904", 0, "pc", 24500),
    ("8901725100087", "Mustard Oil Kachi 1 L", "Pravin", "Staples", "1511", 5, "pc", 19500),
]

DEMO_ACCOUNTS = {
    "admin": {"full_name": "Aarav Mehta", "email": "admin@scan2go.test", "phone": "9000000001"},
    "store": {"full_name": "Ravi Kumar", "email": "store@scan2go.test", "phone": "9000000002"},
    "customer": {"full_name": "Priya Sharma", "email": "customer@scan2go.test", "phone": "9000000003"},
}
DEMO_PASSWORD = "scan2go123"


def _clean_catalogue() -> list[tuple[str, str, str, str, str, int, str, int]]:
    return [row for row in CATALOGUE if row[1].strip() and "placeholder" not in row[1]]


def seed(db: Session) -> None:
    if db.execute(select(func.count(Store.id))).scalar_one() > 0:
        return

    store = Store(name="Scan2Go Mart", code="S2G", logo_text="S2G")
    db.add(store)
    db.flush()

    branches = [
        Branch(
            store_id=store.id,
            name="Scan2Go Central",
            code="CEN",
            address="Plot 42, Linking Road, Andheri West",
            city="Mumbai",
            pincode="400053",
            phone="02240001234",
            gstin="27AAECS1234F1Z5",
            counter_count=1,
        ),
        Branch(
            store_id=store.id,
            name="Scan2Go Thane",
            code="THN",
            address="Shop 7, Viviana Road, Kasarvadavali",
            city="Thane",
            pincode="400601",
            phone="02241234567",
            gstin="27AAECS1234F1Z5",
            counter_count=1,
        ),
    ]
    db.add_all(branches)
    db.flush()

    rows = _clean_catalogue()
    products: list[Product] = []
    for barcode, name, brand, category, hsn, gst, unit, mrp in rows:
        product = Product(
            barcode=barcode,
            name=name,
            brand=brand,
            category=category,
            hsn_code=hsn,
            gst_percent=gst,
            unit=unit,
            mrp_paise=mrp,
            is_active=True,
        )
        products.append(product)
    db.add_all(products)
    db.flush()

    for index, product in enumerate(products):
        mrp = rows[index][7]
        price = mrp
        if index % 7 == 0:
            price = max(100, int(mrp * 0.95))
        db.add(
            BranchProduct(
                branch_id=branches[0].id,
                product_id=product.id,
                price_paise=price,
                stock_qty=40 + (index * 3) % 60,
                low_stock_threshold=6,
            )
        )
        if index % 6 != 5:
            db.add(
                BranchProduct(
                    branch_id=branches[1].id,
                    product_id=product.id,
                    price_paise=price,
                    stock_qty=20 + (index * 5) % 40,
                    low_stock_threshold=5,
                )
            )
    db.flush()

    by_name = {p.name: p for p in products}

    def ids(*names: str) -> list[str]:
        return [by_name[n].id for n in names if n in by_name]

    offers = [
        Offer(
            name="Dairy Morning Saver",
            description="5% off all dairy items every morning",
            offer_type=OfferType.PERCENT,
            discount_percent=5,
            priority=10,
            is_stackable=False,
            branch_id=None,
            is_active=True,
            valid_from=datetime.utcnow() - timedelta(days=1),
        ),
        Offer(
            name="Biscuit 3 For 2",
            description="Buy 3 biscuit packs, get 1 free",
            offer_type=OfferType.BUY_X_GET_Y,
            buy_qty=3,
            get_qty=1,
            priority=20,
            is_stackable=False,
            is_active=True,
        ),
        Offer(
            name="Evening Snack Combo",
            description="Coke 750 ml + Lays 52g at Rs.90",
            offer_type=OfferType.COMBO,
            combo_price_paise=9000,
            priority=5,
            is_stackable=False,
            is_active=True,
        ),
        Offer(
            name="Staples Big Saver",
            description="Flat Rs.50 off on staples above Rs.200",
            offer_type=OfferType.FLAT,
            discount_paise=5000,
            priority=30,
            is_stackable=True,
            is_active=True,
        ),
        Offer(
            name="Thane Local Fresh 10%",
            description="10% off produce at Thane branch",
            offer_type=OfferType.PERCENT,
            discount_percent=10,
            priority=15,
            branch_id=branches[1].id,
            is_active=True,
        ),
    ]
    db.add_all(offers)
    db.flush()

    offer_products: dict[str, list[str]] = {
        "Dairy Morning Saver": ids(
            "Amul Taaza Toned Milk 500 ml",
            "Amul Butter 100 g",
            "Farm Eggs - Tray of 30",
        ),
        "Biscuit 3 For 2": ids("Britannia Good Day Cashew 600 g", "Parle-G Gold 250 g"),
        "Evening Snack Combo": ids("Sprite 750 ml", "Lays Classic Salted 52 g x4"),
        "Staples Big Saver": ids(
            "Tata Salt Iodised 1 kg",
            "Fortune Sunflower Oil 1 L",
            "Basmati Rice Premium 5 kg",
            "Mustard Oil Kachi 1 L",
        ),
        "Thane Local Fresh 10%": ids("Onion - 1 kg", "Tomato - 1 kg", "Potato - 2 kg"),
    }
    for offer in offers:
        for pid in offer_products.get(offer.name, []):
            db.add(OfferProduct(offer_id=offer.id, product_id=pid))

    now = datetime.utcnow()
    db.add_all(
        [
            User(
                role=UserRole.ADMIN,
                email=DEMO_ACCOUNTS["admin"]["email"],
                phone=DEMO_ACCOUNTS["admin"]["phone"],
                full_name=DEMO_ACCOUNTS["admin"]["full_name"],
                password_hash=hash_password(DEMO_PASSWORD),
                is_active=True,
            ),
            User(
                role=UserRole.STORE,
                email=DEMO_ACCOUNTS["store"]["email"],
                phone=DEMO_ACCOUNTS["store"]["phone"],
                full_name=DEMO_ACCOUNTS["store"]["full_name"],
                password_hash=hash_password(DEMO_PASSWORD),
                is_active=True,
                branch_id=branches[0].id,
            ),
            User(
                role=UserRole.CUSTOMER,
                email=DEMO_ACCOUNTS["customer"]["email"],
                phone=DEMO_ACCOUNTS["customer"]["phone"],
                full_name=DEMO_ACCOUNTS["customer"]["full_name"],
                password_hash=hash_password(DEMO_PASSWORD),
                is_active=True,
            ),
        ]
    )
    log.info("seeded store=%s branches=2 products=%d offers=5 users=3", store.code, len(rows))
    db.commit()
    _ = now


def seed_if_empty() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    seed_if_empty()
    print("Seed complete. Demo password:", DEMO_PASSWORD)