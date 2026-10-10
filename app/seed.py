"""Seed: Indian supermarket brands, their city locations, catalogues, offers, accounts."""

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

# ---------------------------------------------------------------------------
# Master catalogue templates. Each supermarket gets its own copy with a fresh,
# check-digit-correct EAN-13 and its own pricing.
# name, brand, category, hsn, gst%, unit, mrp paise, hue
CATALOGUE: list[tuple[str, str, str, str, int, str, int, int]] = [
    ("Amul Taaza Toned Milk 500 ml", "Amul", "Dairy", "0401", 5, "pc", 2800, 205),
    ("Amul Butter 100 g", "Amul", "Dairy", "0405", 12, "pc", 5800, 42),
    ("Amul GoldPaneer 200 g", "Amul", "Dairy", "0406", 5, "pc", 9500, 28),
    ("Britannia Good Day Cashew 600 g", "Britannia", "Bakery", "1905", 18, "pc", 12000, 35),
    ("Parle-G Gold 250 g", "Parle", "Bakery", "1905", 5, "pc", 1000, 48),
    ("Maggi 2-Minute Noodles 70 g", "Nestle", "Instant Food", "1902", 12, "pc", 1400, 8),
    ("Red Label Tea 250 g", "Brooke Bond", "Beverages", "0902", 5, "pc", 16500, 18),
    ("Nescafe Classic Coffee 100 g", "Nestle", "Beverages", "0901", 18, "pc", 34900, 25),
    ("Real Mixed Fruit Juice 1 L", "Real", "Beverages", "2009", 12, "pc", 17900, 55),
    ("Tata Salt Iodised 1 kg", "Tata", "Staples", "2501", 5, "pc", 2800, 210),
    ("Tata Sampann Toor Dal 1 kg", "Tata", "Staples", "0904", 0, "pc", 18500, 32),
    ("Fortune Sunflower Oil 1 L", "Fortune", "Staples", "1511", 5, "pc", 16500, 48),
    ("Basmati Rice Premium 5 kg", "India Gate", "Staples", "1006", 5, "pc", 74900, 40),
    ("Toor Dal Premium 1 kg", "India Gate", "Staples", "0904", 0, "pc", 24500, 30),
    ("Surf Excel Matic 2 L", "Surf", "Home Care", "3402", 18, "pc", 39500, 200),
    ("Vim Dishwash Gel 750 ml", "Vim", "Home Care", "3402", 18, "pc", 15500, 100),
    ("Harpic Toilet Cleaner 1 L", "Harpic", "Home Care", "3402", 18, "pc", 18900, 0),
    ("Colgate Strong Teeth 200 g", "Colgate", "Personal Care", "3306", 18, "pc", 9800, 195),
    ("Dove Beauty Bar 100 g", "Dove", "Personal Care", "3401", 18, "pc", 21900, 210),
    ("Head & Shoulders Shampoo 340 ml", "Head & Shoulders", "Personal Care", "3305", 18, "pc", 39900, 205),
    ("Gillette Mach3 Cartridge 4s", "Gillette", "Personal Care", "8210", 18, "pc", 89900, 25),
    ("Lays Classic Salted 52 g", "Lay's", "Snacks", "2006", 12, "pc", 2000, 45),
    ("Haldiram Aloo Bhujia 400 g", "Haldiram", "Snacks", "2106", 12, "pc", 11000, 30),
    ("Sprite 750 ml", "Coca Cola", "Beverages", "2202", 28, "pc", 4000, 140),
    ("Coca Cola 750 ml", "Coca Cola", "Beverages", "2202", 28, "pc", 4000, 0),
    ("Farm Eggs - Tray of 30", "Local Farm", "Dairy", "0402", 0, "pc", 21000, 50),
    ("Onion - 1 kg", "Local Farm", "Produce", "0701", 0, "kg", 4000, 275),
    ("Tomato - 1 kg", "Local Farm", "Produce", "0702", 0, "kg", 5500, 5),
    ("Potato - 2 kg", "Local Farm", "Produce", "0701", 0, "kg", 6000, 35),
    ("Kit Kat 4-finger 24 g", "Nestle", "Confectionery", "1801", 18, "pc", 1000, 355),
]

# name, code, mark, tagline, accent, ink, price factor, [(branch name, code, address, city, pincode, phone, gstin)]
SUPERMARKETS: list[tuple] = [
    (
        "DMart", "DM", "DM", "Everyday low price", "#E23744", "#8C1119", 1.00,
        [
            ("DMart Andheri West", "DM-MUM-01", "Cross Road A, Lokhandwala", "Mumbai", "400053", "02267120001", "27AAACD1234F1Z5"),
            ("DMart Malad West", "DM-MUM-02", "Maroon Complex, S V Road", "Mumbai", "400064", "02267120002", "27AAACD1234F1Z5"),
            ("DMart Banashankari", "DM-BLR-01", "DC White Complex, 80 Feet Road", "Bengaluru", "560070", "08067120003", "29AAACD1234F1Z5"),
            ("DMart Gopalbari", "DM-DEL-01", "Plot 12, Community Centre", "New Delhi", "110049", "01167120004", "07AAACD1234F1Z5"),
        ],
    ),
    (
        "Big Bazaar", "BB", "BB", "Shop more, pay less", "#E4002B", "#7A0018", 0.97,
        [
            ("Big Bazaar Lalbagh", "BB-BLR-01", " Garuda Mall, Vittal Rao Road", "Bengaluru", "560004", "08045670001", "29AABCB1234F1Z5"),
            ("Big Bazaar Koramangala", "BB-BLR-02", "Sony World Junction, 80 Feet Road", "Bengaluru", "560034", "08045670002", "29AABCB1234F1Z5"),
            ("Big Bazaar Phoenix Marketcity", "BB-CHE-01", "Velachery Main Road", "Chennai", "600042", "04445670003", "33AABCB1234F1Z5"),
        ],
    ),
    (
        "Reliance Digital", "RD", "RD", "Electronics and appliances", "#0F8A8A", "#064B4B", 1.08,
        [
            ("Reliance Digital DLF Cyberhub", "RD-GGN-01", "DLF Cyberhub, Rapid Metro Exit", "Gurugram", "122002", "01244670001", "06AABCD1234F1Z5"),
            ("Reliance Digital Sarath City", "RD-HYD-01", "Sarath City Mall, Banjara Hills", "Hyderabad", "500032", "04044670002", "36AABCD1234F1Z5"),
            ("Reliance Digital Koramangala", "RD-BLR-01", "80 Feet Road, Sony World", "Bengaluru", "560034", "08044670003", "29AABCD1234F1Z5"),
        ],
    ),
    (
        "Star Bazaar", "SB", "SB", "Neighbourhood convenience", "#1B7F4B", "#0A4A2A", 1.03,
        [
            ("Star Bazaar Kasba Road", "SB-PUN-01", "Kasba Road, Camp", "Pune", "411001", "02044560001", "27AABCD1234F1Z5"),
            ("Star Bazaar Brigade Road", "SB-BLR-01", "Brigade Road, near Metro", "Bengaluru", "560001", "08044560002", "29AABCD1234F1Z5"),
            ("Star Bazaar Sector 18", "SB-NOI-01", "Sector 18 Market", "Noida", "201301", "012044560003", "09AABCD1234F1Z5"),
        ],
    ),
    (
        "Zudio", "ZU", "ZU", "Fashion at fixed prices", "#C2185B", "#6A0E31", 0.95,
        [
            ("Zudio Linking Road", "ZU-MUM-01", "Linking Road, Westside Wing", "Mumbai", "400050", "02243440001", "27AACDZ1234F1Z5"),
            ("Zudio Dilli Gate", "ZU-DEL-01", "Dilli Gate West, Punjabi Bagh", "New Delhi", "110033", "01143440002", "07AACDZ1234F1Z5"),
            ("Zudio Brigade Road", "ZU-BLR-01", "Brigade Road", "Bengaluru", "560001", "08043440003", "29AACDZ1234F1Z5"),
        ],
    ),
    (
        "More Supermarket", "MR", "MR", "Your neighbourhood store", "#F2A900", "#8A5F00", 1.05,
        [
            ("More Seshadri Circle", "MR-BLR-01", " Seshadri Circle, near Mayo Hall", "Bengaluru", "560001", "08042330001", "29AACMR1234F1Z5"),
            ("More Adyar", "MR-CHE-01", "LB Road, Adyar", "Chennai", "600020", "04442330002", "33AACMR1234F1Z5"),
            ("More Banjara Hills", "MR-HYD-01", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04042330003", "36AACMR1234F1Z5"),
        ],
    ),
    (
        "METRO Cash & Carry", "MT", "MT", "Wholesale prices, retail ease", "#0057B8", "#003A78", 0.93,
        [
            ("METRO Bhiwandi", "MT-THN-01", "Kalyan Bhiwandi Road", "Thane", "421302", "02241220001", "27AACMT1234F1Z5"),
            ("METRO Andheri East", "MT-MUM-01", "Andheri Kurla Road", "Mumbai", "400059", "02241220002", "27AACMT1234F1Z5"),
            ("METRO Salt Lake", "MT-KOL-01", "Sector V, Salt Lake", "Kolkata", "700091", "03341220003", "19AACMT1234F1Z5"),
        ],
    ),
    (
        "Nilgiris", "NG", "NG", "Fresh every day", "#6A2E8F", "#3F1757", 1.02,
        [
            ("Nilgiris Coimbatore Main", "NG-CJB-01", "100 Feet Road, RS Puram", "Coimbatore", "641002", "04224220001", "33AACNG1234F1Z5"),
            ("Nilgiris Anna Nagar", "NG-CHE-01", "2nd Avenue, Anna Nagar", "Chennai", "600040", "04424220002", "33AACNG1234F1Z5"),
            ("Nilgiris Gachibowli", "NG-HYD-01", "Financial District Road", "Hyderabad", "500032", "04024220003", "36AACNG1234F1Z5"),
        ],
    ),
]

DEMO_ACCOUNTS = {
    "admin": {"full_name": "Aarav Mehta", "email": "admin@scan2go.test", "phone": "9000000001"},
    "store": {"full_name": "Ravi Kumar", "email": "store@scan2go.test", "phone": "9000000002"},
    "customer": {"full_name": "Priya Sharma", "email": "customer@scan2go.test", "phone": "9000000003"},
}
DEMO_PASSWORD = "scan2go123"


def ean13(prefix12: str) -> str:
    """Append the correct EAN-13 check digit to 12 digits."""
    body = prefix12[:12].rjust(12, "0")
    digits = [int(c) for c in body]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return body + str((10 - total % 10) % 10)


def barcode_for(base_index: int, supermarket_index: int) -> str:
    """Deterministic unique valid EAN-13 per supermarket and item."""
    variant = (base_index * 7 + supermarket_index * 3) % 100
    prefix = "890" + f"{supermarket_index:02d}{base_index:03d}{variant:02d}"
    return ean13(prefix)


def seed(db: Session) -> None:
    if db.execute(select(func.count(Store.id))).scalar_one() > 0:
        return

    now = datetime.utcnow()
    catalogue_products: dict[tuple[str, str], Product] = {}

    for sm_index, (name, code, mark, tagline, accent, ink, factor, branch_defs) in enumerate(SUPERMARKETS, start=1):
        store = Store(
            name=name,
            code=code,
            logo_text=mark,
            tagline=tagline,
            accent=accent,
            ink=ink,
        )
        db.add(store)
        db.flush()

        branches: list[Branch] = []
        for bname, bcode, address, city, pincode, phone, gstin in branch_defs:
            branch = Branch(
                store_id=store.id,
                name=bname,
                code=bcode,
                address=address,
                city=city,
                pincode=pincode,
                phone=phone,
                gstin=gstin,
                counter_count=1,
            )
            db.add(branch)
            branches.append(branch)
        db.flush()

        # every supermarket stocks a different slice of the master catalogue
        slice_start = (sm_index * 5) % len(CATALOGUE)
        picks = [CATALOGUE[(slice_start + i) % len(CATALOGUE)] for i in range(18)]
        picks += [CATALOGUE[(slice_start + i) % len(CATALOGUE)] for i in range(5)]

        priced: list[tuple[Product, int]] = []
        for p_index, (pname, brand, category, hsn, gst, unit, mrp, hue) in enumerate(picks):
            price = max(100, int(mrp * factor))
            if p_index % 6 == 0:
                price = max(100, int(price * 0.94))
            product = Product(
                supermarket_id=store.id,
                barcode=barcode_for(p_index, sm_index),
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
            catalogue_products[(code, pname)] = product
            priced.append((product, price))
        db.flush()

        for p_index, (product, price) in enumerate(priced):
            for b_index, branch in enumerate(branches):
                if (p_index + b_index) % 7 == 6 and b_index > 0:
                    continue  # some items are not stocked at every branch
                db.add(
                    BranchProduct(
                        branch_id=branch.id,
                        product_id=product.id,
                        price_paise=price,
                        stock_qty=25 + ((p_index * 7 + b_index * 11) % 70),
                        low_stock_threshold=6,
                        batch_no=f"B{sm_index}{b_index + 1}{p_index % 9}",
                    )
                )
        db.flush()

        _seed_offers(db, store, branches, code, catalogue_products)
        log.info("seeded %s with %d branches and %d products", name, len(branches), len(picks))

    _seed_staff(db)
    log.info("seed complete: %d supermarkets", len(SUPERMARKETS))
    db.commit()
    _ = now


def _seed_offers(
    db: Session, store: Store, branches: list[Branch], code: str, catalogue: dict
) -> None:
    def pid(item: str) -> str | None:
        p = catalogue.get((code, item))
        return p.id if p else None

    plan = [
        (
            "Dairy Fresh Saver",
            "5% off every dairy item",
            OfferType.PERCENT,
            ["Amul Taaza Toned Milk 500 ml", "Amul Butter 100 g", "Farm Eggs - Tray of 30"],
            dict(discount_percent=5, priority=10, is_stackable=False),
        ),
        (
            "Snack Attack Combo",
            "Coke 750 ml + Lays 52 g at Rs.55",
            OfferType.COMBO,
            ["Sprite 750 ml", "Coca Cola 750 ml", "Lays Classic Salted 52 g"],
            dict(combo_price_paise=5500, priority=5, is_stackable=False),
        ),
        (
            "Biscuit Bonanza",
            "Buy 3 biscuit packs, get 1 free",
            OfferType.BUY_X_GET_Y,
            ["Britannia Good Day Cashew 600 g", "Parle-G Gold 250 g", "Kit Kat 4-finger 24 g"],
            dict(buy_qty=3, get_qty=1, priority=20, is_stackable=False),
        ),
        (
            "Monthly Essentials",
            "Flat Rs.40 off on staples",
            OfferType.FLAT,
            [
                "Tata Salt Iodised 1 kg",
                "Fortune Sunflower Oil 1 L",
                "Basmati Rice Premium 5 kg",
                "Toor Dal Premium 1 kg",
            ],
            dict(discount_paise=4000, priority=30, is_stackable=True),
        ),
    ]

    for title, desc, otype, items, extra in plan:
        ids = [pid(i) for i in items]
        ids = [i for i in ids if i]
        if len(ids) < 2:
            continue
        offer = Offer(
            name=title,
            description=desc,
            offer_type=otype,
            branch_id=branches[0].id if len(branches) == 1 else None,
            is_active=True,
            valid_from=datetime.utcnow() - timedelta(days=1),
            **extra,
        )
        db.add(offer)
        db.flush()
        for p in ids:
            db.add(OfferProduct(offer_id=offer.id, product_id=p))


def _seed_staff(db: Session) -> None:
    first_branch = db.scalars(select(Branch).order_by(Branch.name)).first()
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
                branch_id=first_branch.id if first_branch else None,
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


def seed_if_empty() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_if_empty()
    print("Seed complete. Demo password:", DEMO_PASSWORD)