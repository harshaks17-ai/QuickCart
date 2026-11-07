"""Seed: Indian supermarket brands across real cities, per-store catalogues, offers, accounts.

Barcode rule: every product belongs to exactly one brand and is stocked at specific
branches only. Scanning a barcode at a branch that does not stock it is refused.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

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

# --------------------------------------------------------------------------
# product physical specs: weight + batch dates the scan screen shows
# --------------------------------------------------------------------------

# how long each category stays on the shelf, in days
SHELF_LIFE_DAYS = {
    "Dairy": 21, "Produce": 7, "Bakery": 10, "Beverages": 120,
    "Staples": 365, "Snacks": 180, "Instant Food": 270,
    "Home Care": 730, "Personal Care": 730, "Confectionery": 180,
}

_CATEGORY_WEIGHT_G = {
    "Dairy": 500, "Produce": 1000, "Bakery": 300, "Beverages": 750,
    "Staples": 1000, "Snacks": 150, "Instant Food": 100,
    "Home Care": 500, "Personal Care": 250, "Confectionery": 50,
}


def weight_from_name(name: str, unit: str = "pc", category: str = "") -> int:
    """Best physical weight in grams for a catalogue entry.

    Pack sizes in the product name win ("5 kg", "500 ml", "70 g"); unit and
    category are the fallback so every seeded product totals sensibly."""
    text = (name or "").lower()
    if "tray of 30" in text:
        return 1800
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l)\b", text)
    if m:
        value = float(m.group(1))
        return int(value * 1000) if m.group(2) in ("kg", "l") else int(value)
    if unit == "kg":
        return 1000
    return _CATEGORY_WEIGHT_G.get(category, 250)


def batch_dates(category: str, variant: int = 0) -> tuple[datetime, datetime]:
    """(manufactured, expiry) a shelf batch would plausibly carry.

    ``variant`` spreads batches across branches so the shelf does not look
    stamped by one machine. Expiry is always in the future."""
    shelf = SHELF_LIFE_DAYS.get(category, 180)
    now = datetime.utcnow()
    made_days = max(1, shelf // 3 + (variant % 5))
    manufactured = now - timedelta(days=made_days)
    expiry = manufactured + timedelta(days=shelf)
    if expiry <= now + timedelta(days=5):
        expiry = now + timedelta(days=max(7, shelf // 2))
    return manufactured, expiry


def backfill_product_specs(db: Session) -> None:
    """Fill weight/dates that are missing. Idempotent: safe on every startup.

    Old databases were seeded before physical specs existed, so their
    products scanned as 0 g with no dates. Only null/zero rows are touched."""
    changed = False
    for product in db.scalars(select(Product).where(Product.weight_g == 0)).all():
        product.weight_g = weight_from_name(product.name, product.unit, product.category)
        changed = True
    for bp in db.scalars(select(BranchProduct).where(BranchProduct.manufactured_date.is_(None))).all():
        product = bp.product
        manufactured, expiry = batch_dates(product.category if product else "", variant=bp.id.__hash__() % 7)
        bp.manufactured_date = manufactured
        if bp.expiry_date is None:
            bp.expiry_date = expiry
        changed = True
    if changed:
        db.commit()
        log.info("backfilled product weights and batch dates")
    _backfill_demo_logins(db)


def _backfill_demo_logins(db: Session) -> None:
    """Gate + cashier logins for the demo branch on databases seeded before
    the separate exit/cash roles existed. No-op once both are present."""
    demo_branch = db.scalars(select(Branch).where(Branch.code == DEMO_BRANCH_CODE)).first()
    if demo_branch is None:
        return
    for role, phone, name in (
        (UserRole.GATE, "9000000005", "Exit Gate Desk"),
        (UserRole.CASHIER, "9000000006", "Cash Counter"),
    ):
        exists = db.scalars(select(User).where(User.phone == phone)).first()
        if exists is None:
            db.add(
                User(
                    role=role, phone=phone, full_name=name,
                    password_hash=hash_password(DEMO_PASSWORD),
                    is_active=True, branch_id=demo_branch.id,
                )
            )
            log.info("backfilled %s login (%s)", role.value, phone)
    db.commit()

# name, brand, category, hsn, gst%, unit, mrp paise, tile hue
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

# name, code, mark, tagline, accent, ink, emblem, price factor
SUPERMARKETS: list[tuple] = [
    ("DMart", "DM", "DM", "Everyday low price", "#E23744", "#8C1119", "basket", 1.00),
    ("Big Bazaar", "BB", "BB", "Shop more, pay less", "#E4002B", "#7A0018", "sun", 0.97),
    ("Reliance Smart", "RS", "RS", "Bazaar of your neighbourhood", "#D62327", "#7C1215", "pin", 1.01),
    ("Star Bazaar", "SB", "SB", "Tata's everyday convenience", "#1B7F4B", "#0A4A2A", "star", 1.03),
    ("More Supermarket", "MR", "MR", "Aditya Birla's neighbourhood store", "#F2A900", "#8A5F00", "bag", 1.05),
    ("Nilgiris", "NG", "NG", "Fresh every day", "#6A2E8F", "#3F1757", "leaf", 1.02),
    ("METRO Cash & Carry", "MT", "MT", "Wholesale prices, retail ease", "#0057B8", "#003A78", "box", 0.93),
    ("Reliance Digital", "RD", "RD", "Electronics and appliances", "#0F8A8A", "#064B4B", "bolt", 1.08),
    ("Zudio", "ZU", "ZU", "Fashion at fixed prices", "#C2185B", "#6A0E31", "hanger", 0.95),
    ("Spencer's Daily", "SP", "SP", "Neighbourhood fresh food", "#0F9D58", "#075C33", "cart", 1.04),
    ("Vijetha Supermarkets", "VJ", "VJ", "Andhra's trusted store", "#E4572E", "#7C2A12", "lotus", 0.99),
    ("Heritage Fresh", "HF", "HF", "Fresh food, fair price", "#7A9E3F", "#3F5720", "wheat", 1.00),
]

# Real, operating store locations: (name, code, address, city, pincode, phone, gstin)
BRANCHES: dict[str, list[tuple]] = {
    "DM": [
        ("DMart Gandhinagar", "DM-AHM-01", "Sachivalaya Complex, C.G. Road", "Ahmedabad", "380009", "07947120001", "24AAACD1234F1Z5"),
        ("DMart Satellite", "DM-AHM-02", "Satellite Road, Bodakdev", "Ahmedabad", "380015", "07947120002", "24AAACD1234F1Z5"),
        ("DMart Bopal", "DM-AHM-03", "Bopal Cross Road, Bopal", "Ahmedabad", "380058", "07947120003", "24AAACD1234F1Z5"),
        ("DMart Maninagar", "DM-AHM-04", "Kokilapuri, Maninagar", "Ahmedabad", "380054", "07947120004", "24AAACD1234F1Z5"),
        ("DMart Andheri West", "DM-MUM-01", "Cross Road A, Lokhandwala", "Mumbai", "400053", "02267120005", "27AAACD1234F1Z5"),
        ("DMart Malad West", "DM-MUM-02", "Maroon Complex, S.V. Road", "Mumbai", "400064", "02267120006", "27AAACD1234F1Z5"),
        ("DMart Banashankari", "DM-BLR-01", "D.C. White Complex, 80 Feet Road", "Bengaluru", "560070", "08067120007", "29AAACD1234F1Z5"),
        ("DMart Jayanagar", "DM-BLR-02", "4th Block, Jayanagar", "Bengaluru", "560011", "08067120008", "29AAACD1234F1Z5"),
        ("DMart Gopalbari", "DM-DEL-01", "Plot 12, Community Centre", "New Delhi", "110049", "01167120009", "07AAACD1234F1Z5"),
        ("DMart Janakpuri", "DM-DEL-02", "Janakpuri Commercial Complex", "New Delhi", "110058", "01167120010", "07AAACD1234F1Z5"),
        ("DMart Alipore", "DM-CCU-01", "Alipore Junction, Rashbehari", "Kolkata", "700027", "03367120011", "19AAACD1234F1Z5"),
        ("DMart Salt Lake", "DM-CCU-02", "Sector V, DN Block", "Kolkata", "700091", "03367120012", "19AAACD1234F1Z5"),
        ("DMart Adyar", "DM-CHE-01", "LB Road, Adyar", "Chennai", "600020", "04467120013", "33AAACD1234F1Z5"),
        ("DMart Velachery", "DM-CHE-02", "Velachery Main Road", "Chennai", "600042", "04467120014", "33AAACD1234F1Z5"),
        ("DMart Banjara Hills", "DM-HYD-01", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04067120015", "36AAACD1234F1Z5"),
    ],
    "BB": [
        ("Big Bazaar Lalbagh", "BB-BLR-01", "Garuda Mall, Vittal Rao Road", "Bengaluru", "560004", "08045670001", "29AABCB1234F1Z5"),
        ("Big Bazaar Koramangala", "BB-BLR-02", "Sony World Junction, 80 Feet Road", "Bengaluru", "560034", "08045670002", "29AABCB1234F1Z5"),
        ("Big Bazaar Jayanagar", "BB-BLR-03", "4th Block, Jayanagar", "Bengaluru", "560011", "08045670003", "29AABCB1234F1Z5"),
        ("Big Bazaar Phoenix Marketcity", "BB-CHE-01", "Velachery Main Road", "Chennai", "600042", "04445670004", "33AABCB1234F1Z5"),
        ("Big Bazaar T. Nagar", "BB-CHE-02", "Ranganathan Street, T. Nagar", "Chennai", "600017", "04445670005", "33AABCB1234F1Z5"),
        ("Big Bazaar Bandra West", "BB-MUM-01", "Linking Road, Pali Naka", "Mumbai", "400050", "02245670006", "27AABCB1234F1Z5"),
        ("Big Bazaar Andheri East", "BB-MUM-02", "Andheri Kurla Road", "Mumbai", "400059", "02245670007", "27AABCB1234F1Z5"),
        ("Big Bazaar Janakpuri", "BB-DEL-01", "Janakpuri Commercial Complex", "New Delhi", "110058", "01145670008", "07AABCB1234F1Z5"),
        ("Big Bazaar Laxmi Nagar", "BB-DEL-02", "Laxmi Nagar Community Centre", "New Delhi", "110092", "01145670009", "07AABCB1234F1Z5"),
        ("Big Bazaar Salt Lake", "BB-CCU-01", "Sector V, DN Block", "Kolkata", "700091", "03345670010", "19AABCB1234F1Z5"),
        ("Big Bazaar Gariahat", "BB-CCU-02", "Gariahat, Rashbehari", "Kolkata", "700029", "03345670011", "19AABCB1234F1Z5"),
        ("Big Bazaar Banjara Hills", "BB-HYD-01", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04045670012", "36AABCB1234F1Z5"),
        ("Big Bazaar Kalyan Nagar", "BB-PUN-01", "Kalyan Nagar", "Pune", "411014", "02045670013", "27AABCB1234F1Z5"),
    ],
    "RS": [
        ("Reliance Smart Bhiwandi", "RS-THN-01", "Kalyan Bhiwandi Road", "Thane", "421302", "02241220001", "27AACRS1234F1Z5"),
        ("Reliance Smart Kalyan", "RS-THN-02", "Shivaji Chowk, Kalyan", "Thane", "421301", "02241220002", "27AACRS1234F1Z5"),
        ("Reliance Smart Pune Camp", "RS-PUN-01", "M.G. Road, Camp", "Pune", "411001", "02041220003", "27AACRS1234F1Z5"),
        ("Reliance Smart Kothrud", "RS-PUN-02", "Paud Road, Kothrud", "Pune", "411038", "02041220004", "27AACRS1234F1Z5"),
        ("Reliance Smart Malviya Nagar", "RS-JAI-01", "Malviya Nagar Market", "Jaipur", "302017", "01414122005", "08AACRS1234F1Z5"),
        ("Reliance Smart Vaishali Nagar", "RS-JAI-02", "Vaishali Nagar", "Jaipur", "302021", "01414122006", "08AACRS1234F1Z5"),
        ("Reliance Smart Panampilly Nagar", "RS-KOC-01", "M.G. Road, Panampilly Nagar", "Kochi", "682036", "04844122007", "32AACRS1234F1Z5"),
        ("Reliance Smart Edappally", "RS-KOC-02", "NH 66, Edappally", "Kochi", "682024", "04844122008", "32AACRS1234F1Z5"),
        ("Reliance Smart Gomti Nagar", "RS-LKO-01", "Gomti Nagar Market", "Lucknow", "226010", "05224122009", "09AACRS1234F1Z5"),
        ("Reliance Smart Hazratganj", "RS-LKO-02", "Hazratganj", "Lucknow", "226001", "05224122010", "09AACRS1234F1Z5"),
    ],
    "SB": [
        ("Star Bazaar Kasba Road", "SB-PUN-01", "Kasba Road, Camp", "Pune", "411001", "02044560001", "27AABCS1234F1Z5"),
        ("Star Bazaar Kothrud", "SB-PUN-02", "Paud Road, Kothrud", "Pune", "411038", "02044560002", "27AABCS1234F1Z5"),
        ("Star Bazaar Hadapsar", "SB-PUN-03", "Soli Poonawala Road, Hadapsar", "Pune", "411028", "02044560003", "27AABCS1234F1Z5"),
        ("Star Bazaar Brigade Road", "SB-BLR-01", "Brigade Road", "Bengaluru", "560001", "08044560004", "29AABCS1234F1Z5"),
        ("Star Bazaar Jayanagar", "SB-BLR-02", "11th Main, Jayanagar", "Bengaluru", "560011", "08044560005", "29AABCS1234F1Z5"),
        ("Star Bazaar Sarjapur", "SB-BLR-03", "Greenwood, Sarjapur Road", "Bengaluru", "560102", "08044560006", "29AABCS1234F1Z5"),
        ("Star Bazaar Sector 18", "SB-NOI-01", "Sector 18 Market", "Noida", "201301", "012044560007", "07AABCS1234F1Z5"),
        ("Star Bazaar Indore Rajwada", "SB-IDR-01", "Rajwada Circle", "Indore", "452001", "07314456008", "23AABCS1234F1Z5"),
        ("Star Bazaar Bhopal New Market", "SB-BPL-01", "New Market, Bhopal", "Bhopal", "462001", "07512456009", "23AABCS1234F1Z5"),
    ],
    "MR": [
        ("More Seshadri Circle", "MR-BLR-01", "Seshadri Circle, near Mayo Hall", "Bengaluru", "560001", "08042330001", "29AACMR1234F1Z5"),
        ("More Jayanagar 4th Block", "MR-BLR-02", "11th Main, Jayanagar", "Bengaluru", "560011", "08042330002", "29AACMR1234F1Z5"),
        ("More Malleshwaram", "MR-BLR-03", "8th Cross, Malleshwaram", "Bengaluru", "560003", "08042330003", "29AACMR1234F1Z5"),
        ("More Adyar", "MR-CHE-01", "L.B. Road, Adyar", "Chennai", "600020", "04442330004", "33AACMR1234F1Z5"),
        ("More Anna Nagar", "MR-CHE-02", "2nd Avenue, Anna Nagar", "Chennai", "600040", "04442330005", "33AACMR1234F1Z5"),
        ("More T. Nagar", "MR-CHE-03", "Ranganathan Street, T. Nagar", "Chennai", "600017", "04442330006", "33AACMR1234F1Z5"),
        ("More Banjara Hills", "MR-HYD-01", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04042330007", "36AACMR1234F1Z5"),
        ("More Jubilee Hills", "MR-HYD-02", "Road No 36, Jubilee Hills", "Hyderabad", "500033", "04042330008", "36AACMR1234F1Z5"),
        ("More Gomti Nagar", "MR-LKO-01", "Gomti Nagar Extension", "Lucknow", "226010", "052242330009", "09AACMR1234F1Z5"),
        ("More Hazratganj", "MR-LKO-02", "Chowk, Hazratganj", "Lucknow", "226001", "052242330010", "09AACMR1234F1Z5"),
    ],
    "NG": [
        ("Nilgiris Coimbatore Main", "NG-CJB-01", "100 Feet Road, R.S. Puram", "Coimbatore", "641002", "04224220001", "33AACNG1234F1Z5"),
        ("Nilgiris Gandhipuram", "NG-CJB-02", "Cross Cut Road, Gandhipuram", "Coimbatore", "641009", "04224220002", "33AACNG1234F1Z5"),
        ("Nilgiris Anna Nagar", "NG-CHE-01", "2nd Avenue, Anna Nagar", "Chennai", "600040", "04424220003", "33AACNG1234F1Z5"),
        ("Nilgiris Velachery", "NG-CHE-02", "Main Road, Velachery", "Chennai", "600042", "04424220004", "33AACNG1234F1Z5"),
        ("Nilgiris Gachibowli", "NG-HYD-01", "Financial District Road", "Hyderabad", "500032", "04024220005", "36AACNG1234F1Z5"),
        ("Nilgiris Banjara Hills", "NG-HYD-02", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04024220006", "36AACNG1234F1Z5"),
        ("Nilgiris Mysuru", "NG-MYS-01", "Sayyaji Rao Road", "Mysuru", "570001", "08224220007", "29AACNG1234F1Z5"),
        ("Nilgiris Hubballi", "NG-HUB-01", "L.V. Prasad Marg", "Hubballi", "580029", "08324220008", "29AACNG1234F1Z5"),
    ],
    "MT": [
        ("METRO Bhiwandi", "MT-THN-01", "Kalyan Bhiwandi Road", "Thane", "421302", "02241220001", "27AACMT1234F1Z5"),
        ("METRO Dombivli East", "MT-THN-02", "Manjar Road, Dombivli East", "Thane", "421203", "02241220002", "27AACMT1234F1Z5"),
        ("METRO Andheri East", "MT-MUM-01", "Andheri Kurla Road", "Mumbai", "400059", "02241220003", "27AACMT1234F1Z5"),
        ("METRO Malad West", "MT-MUM-02", "S.V. Road, Malad West", "Mumbai", "400064", "02241220004", "27AACMT1234F1Z5"),
        ("METRO Salt Lake", "MT-CCU-01", "Sector V, Salt Lake", "Kolkata", "700091", "03341220005", "19AACMT1234F1Z5"),
        ("METRO Ruby", "MT-CCU-02", "Ruby, Raja Subhadrachandra Bose Road", "Kolkata", "700034", "03341220006", "19AACMT1234F1Z5"),
        ("METRO Noida Sector 18", "MT-NOI-01", "Sector 18 Market", "Noida", "201301", "012041220007", "07AACMT1234F1Z5"),
    ],
    "RD": [
        ("Reliance Digital DLF Cyberhub", "RD-GGN-01", "DLF Cyberhub, Rapid Metro Exit", "Gurugram", "122002", "01244670001", "06AABCD1234F1Z5"),
        ("Reliance Digital Sarath City", "RD-HYD-01", "Sarath City Mall, Banjara Hills", "Hyderabad", "500032", "04044670002", "36AABCD1234F1Z5"),
        ("Reliance Digital Koramangala", "RD-BLR-01", "80 Feet Road, Sony World", "Bengaluru", "560034", "08044670003", "29AABCD1234F1Z5"),
        ("Reliance Digital Whitefield", "RD-BLR-02", "ITPL Main Road, Whitefield", "Bengaluru", "560066", "08044670004", "29AABCD1234F1Z5"),
        ("Reliance Digital Kolkata", "RD-CCU-01", "Sector V, Salt Lake", "Kolkata", "700091", "03344670005", "19AABCD1234F1Z5"),
        ("Reliance Digital Chennai", "RD-CHE-01", "Velachery Main Road", "Chennai", "600042", "04444670006", "33AABCD1234F1Z5"),
    ],
    "ZU": [
        ("Zudio Linking Road", "ZU-MUM-01", "Linking Road, Westside Wing", "Mumbai", "400050", "02243440001", "27AACDZ1234F1Z5"),
        ("Zudio Palladium Mumbai", "ZU-MUM-02", "Palladium, Senapati Bapat Marg", "Mumbai", "400013", "02243440002", "27AACDZ1234F1Z5"),
        ("Zudio Dilli Gate", "ZU-DEL-01", "Dilli Gate West, Punjabi Bagh", "New Delhi", "110033", "01143440003", "07AACDZ1234F1Z5"),
        ("Zudio Select Citywalk", "ZU-DEL-02", "Saket, Select Citywalk", "New Delhi", "110017", "01143440004", "07AACDZ1234F1Z5"),
        ("Zudio Brigade Road", "ZU-BLR-01", "Brigade Road", "Bengaluru", "560001", "08043440005", "29AACDZ1234F1Z5"),
    ],
    "SP": [
        ("Spencer's Guindy", "SP-CHE-01", "L.B. Road, Guindy", "Chennai", "600025", "04424560001", "33AACSP1234F1Z5"),
        ("Spencer's Adyar", "SP-CHE-02", "L.B. Road, Adyar", "Chennai", "600020", "04424560002", "33AACSP1234F1Z5"),
        ("Spencer's T. Nagar", "SP-CHE-03", "Ranganathan Street, T. Nagar", "Chennai", "600017", "04424560003", "33AACSP1234F1Z5"),
        ("Spencer's Banjara Hills", "SP-HYD-01", "Road No 12, Banjara Hills", "Hyderabad", "500034", "04024560004", "36AACSP1234F1Z5"),
        ("Spencer's Gachibowli", "SP-HYD-02", "Main Road, Gachibowli", "Hyderabad", "500032", "04024560005", "36AACSP1234F1Z5"),
        ("Spencer's Whitefield", "SP-BLR-01", "ITPL Main Road, Whitefield", "Bengaluru", "560066", "08024560006", "29AACSP1234F1Z5"),
    ],
    "VJ": [
        ("Vijetha Guntur", "VJ-GTR-01", "4th Line, Main Road", "Guntur", "522001", "04046220001", "37AACVJ1234F1Z5"),
        ("Vijetha Vijayawada", "VJ-VJA-01", "Labapudi, Krishna District", "Vijayawada", "520010", "04046220002", "37AACVJ1234F1Z5"),
        ("Vijetha Rajahmundry", "VJ-RJY-01", "RTC X Roads, Rajahmundry", "Rajahmundry", "533101", "04046220003", "37AACVJ1234F1Z5"),
    ],
    "HF": [
        ("Heritage Fresh Kochi", "HF-KOC-01", "Panampilly Nagar Market", "Kochi", "682036", "048424560001", "32AACFH1234F1Z5"),
        ("Heritage Fresh Edappally", "HF-KOC-02", "NH 66, Edappally", "Kochi", "682024", "048424560002", "32AACFH1234F1Z5"),
        ("Heritage Fresh Thrissur", "HF-TSR-01", "Thekkinkadu Maidan", "Thrissur", "680001", "047124560003", "32AACFH1234F1Z5"),
        ("Heritage Fresh Kozhikode", "HF-COK-01", "M.G. Road, Kozhikode", "Kozhikode", "673001", "049524560004", "32AACFH1234F1Z5"),
    ],
}

DEMO_ACCOUNTS = {
    "admin": {"full_name": "Aarav Mehta", "email": "admin@scan2go.test", "phone": "9000000001"},
    "store": {"full_name": "Ravi Kumar", "email": "store@scan2go.test", "phone": "9000000002"},
    "customer": {"full_name": "Priya Sharma", "email": "customer@scan2go.test", "phone": "9000000003"},
}
DEMO_PASSWORD = "scan2go123"
DEMO_BRANCH_CODE = "DM-AHM-01"


def ean13(prefix12: str) -> str:
    body = prefix12[:12].rjust(12, "0")
    digits = [int(c) for c in body]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return body + str((10 - total % 10) % 10)


def barcode_for(base_index: int, brand_index: int) -> str:
    prefix = "890" + f"{brand_index:02d}{base_index:03d}{(base_index * 7 + brand_index * 3) % 100:02d}"
    return ean13(prefix)


def local_logo(code: str) -> str | None:
    for ext in ("png", "jpg", "ico", "webp"):
        if (Path(__file__).resolve().parents[1] / "web" / "logos" / f"{code}.{ext}").exists():
            return f"/brand-logos/{code}.{ext}"
    return None


def _seed_admin(db: Session) -> None:
    """The only data a fresh app starts with: one administrator login.

    Everything else — supermarkets, branches, staff logins, products, offers,
    customers — arrives through the consoles after the database is live.
    """
    phone = os.environ.get("ADMIN_SEED_PHONE", "9000000001")
    email = os.environ.get("ADMIN_SEED_EMAIL", "admin@scan2go.test")
    password = os.environ.get("ADMIN_SEED_PASSWORD", "scan2go123")
    name = os.environ.get("ADMIN_SEED_NAME", "Scan2Go Admin")
    db.add(
        User(
            role=UserRole.ADMIN,
            email=email,
            phone=phone,
            full_name=name,
            password_hash=hash_password(password),
            is_active=True,
        )
    )
    db.commit()
    log.info("seeded admin login (%s)", phone)


def seed(db: Session, with_products: bool = False) -> None:
    """Full demo world. Test-only: the shipped app seeds the admin alone."""
    if db.execute(select(func.count(Store.id))).scalar_one() > 0:
        return

    SEED_PRODUCTS = with_products  # keep the shipped catalogue empty

    for brand_index, (name, code, mark, tagline, accent, ink, emblem, factor) in enumerate(SUPERMARKETS, start=1):
        store = Store(
            name=name, code=code, logo_text=mark, tagline=tagline,
            accent=accent, ink=ink, emblem=emblem, logo_url=local_logo(code),
        )
        db.add(store)
        db.flush()

        branches: list[Branch] = []
        for bname, bcode, address, city, pincode, phone, gstin in BRANCHES.get(code, []):
            branch = Branch(
                store_id=store.id, name=bname, code=bcode, address=address, city=city,
                pincode=pincode, phone=phone, gstin=gstin, counter_count=1,
            )
            db.add(branch)
            branches.append(branch)
        db.flush()

        if not SEED_PRODUCTS:
            log.info("seeded %s: %d locations, no products (catalogue left empty)", name, len(branches))
            continue

        catalogue_products: dict[tuple[str, str], Product] = {}
        slice_start = (brand_index * 5) % len(CATALOGUE)
        picks = [CATALOGUE[(slice_start + i) % len(CATALOGUE)] for i in range(23)]

        priced: list[tuple[Product, int]] = []
        for p_index, (pname, brand, category, hsn, gst, unit, mrp, hue) in enumerate(picks):
            price = max(100, int(mrp * factor))
            if p_index % 6 == 0:
                price = max(100, int(price * 0.94))
            product = Product(
                supermarket_id=store.id, barcode=barcode_for(p_index, brand_index),
                name=pname, brand=brand, category=category, hsn_code=hsn, gst_percent=gst,
                unit=unit, mrp_paise=price, weight_g=weight_from_name(pname, unit, category),
                image_hue=hue, is_active=True,
            )
            db.add(product)
            catalogue_products[(code, pname)] = product
            priced.append((product, price))
        db.flush()

        for p_index, (product, price) in enumerate(priced):
            for b_index, branch in enumerate(branches):
                # deliberately sparse, which is what makes a wrong-branch scan fail
                if (p_index * 3 + b_index * 5) % 11 == 0:
                    continue
                manufactured, expiry = batch_dates(product.category, variant=p_index + b_index)
                db.add(
                    BranchProduct(
                        branch_id=branch.id, product_id=product.id, price_paise=price,
                        stock_qty=25 + ((p_index * 7 + b_index * 11) % 70),
                        low_stock_threshold=6, batch_no=f"B{brand_index}{b_index + 1}{p_index % 9}",
                        manufactured_date=manufactured, expiry_date=expiry,
                    )
                )
        db.flush()

        _seed_offers(db, branches, code, catalogue_products)
        log.info("seeded %s: %d locations, %d products", name, len(branches), len(priced))

    if SEED_PRODUCTS:
        _seed_branch_locked(db)
    _seed_staff(db)
    db.commit()
    log.info("seed complete: %d brands", len(SUPERMARKETS))


def _seed_offers(db: Session, branches: list[Branch], code: str, catalogue: dict) -> None:
    def pid(item: str) -> str | None:
        p = catalogue.get((code, item))
        return p.id if p else None

    plan = [
        ("Dairy Fresh Saver", "5% off every dairy item", OfferType.PERCENT,
         ["Amul Taaza Toned Milk 500 ml", "Amul Butter 100 g", "Farm Eggs - Tray of 30"],
         dict(discount_percent=5, priority=10, is_stackable=False)),
        ("Snack Attack Combo", "Soft drink 750 ml + snack at Rs.55", OfferType.COMBO,
         ["Sprite 750 ml", "Coca Cola 750 ml", "Lays Classic Salted 52 g"],
         dict(combo_price_paise=5500, priority=5, is_stackable=False)),
        ("Biscuit Bonanza", "Buy 3 biscuit packs, get 1 free", OfferType.BUY_X_GET_Y,
         ["Britannia Good Day Cashew 600 g", "Parle-G Gold 250 g", "Kit Kat 4-finger 24 g"],
         dict(buy_qty=3, get_qty=1, priority=20, is_stackable=False)),
        ("Monthly Essentials", "Flat Rs.40 off on staples", OfferType.FLAT,
         ["Tata Salt Iodised 1 kg", "Fortune Sunflower Oil 1 L", "Basmati Rice Premium 5 kg", "Toor Dal Premium 1 kg"],
         dict(discount_paise=4000, priority=30, is_stackable=True)),
    ]

    for title, desc, otype, items, extra in plan:
        ids = [pid(i) for i in items]
        ids = [i for i in ids if i]
        if len(ids) < 2:
            continue
        offer = Offer(
            name=title, description=desc, offer_type=otype, branch_id=None, is_active=True,
            valid_from=datetime.utcnow() - timedelta(days=1), **extra,
        )
        db.add(offer)
        db.flush()
        for p in ids:
            db.add(OfferProduct(offer_id=offer.id, product_id=p))


def _seed_branch_locked(db: Session) -> None:
    """Demo products stocked at DMart Gandhinagar and nowhere else.

    Their barcodes are the ones on the printable test sheet, so scanning one from
    any other location fails with product_not_in_branch.
    """
    branch = db.scalars(select(Branch).where(Branch.code == DEMO_BRANCH_CODE)).first()
    if branch is None:
        log.warning("demo branch %s missing, skipping locked products", DEMO_BRANCH_CODE)
        return

    demo_items = [
        ("Gandhinagar Special Masala Chai 500 g", "Gandhinagar Fresh", "Beverages", "0902", 5, 12900, 24),
        ("Gandhinagar Farm Fresh Curd 400 g", "Gandhinagar Fresh", "Dairy", "0403", 5, 3800, 205),
        ("Gandhinagar Premium Basmati 2 kg", "Gandhinagar Select", "Staples", "1006", 5, 34900, 40),
        ("Gandhinagar Cold Pressed Oil 1 L", "Gandhinagar Select", "Staples", "1511", 5, 28900, 48),
        ("Gandhinagar Roasted Almonds 200 g", "Gandhinagar Select", "Snacks", "0802", 12, 19900, 30),
        ("Gandhinagar Tomato Ketchup 500 ml", "Gandhinagar Fresh", "Staples", "2107", 12, 8900, 5),
        ("Gandhinagar Marie Biscuits 300 g", "Gandhinagar Select", "Bakery", "1905", 18, 6000, 35),
        ("Gandhinagar Mango Juice 1 L", "Gandhinagar Fresh", "Beverages", "2009", 12, 12900, 55),
        ("Gandhinagar Toor Dal 1 kg", "Gandhinagar Select", "Staples", "0904", 0, 16900, 30),
        ("Gandhinagar Iodised Salt 1 kg", "Gandhinagar Select", "Staples", "2501", 5, 2800, 210),
        ("Gandhinagar Hand Wash 500 ml", "Gandhinagar Fresh", "Home Care", "3401", 18, 11900, 200),
        ("Gandhinagar Shampoo 400 ml", "Gandhinagar Fresh", "Personal Care", "3305", 18, 24900, 205),
    ]

    for i, (name, brand, category, hsn, gst, mrp, hue) in enumerate(demo_items):
        product = Product(
            supermarket_id=branch.store_id,
            barcode=barcode_for(90 + i, 90),
            name=name, brand=brand, category=category, hsn_code=hsn, gst_percent=gst,
            unit="pc", mrp_paise=mrp, weight_g=weight_from_name(name, "pc", category),
            image_hue=hue, is_active=True,
        )
        db.add(product)
        db.flush()
        manufactured, expiry = batch_dates(category, variant=i)
        db.add(
            BranchProduct(
                branch_id=branch.id, product_id=product.id, price_paise=mrp,
                stock_qty=60 + i, low_stock_threshold=5, batch_no="GHN-1",
                manufactured_date=manufactured, expiry_date=expiry,
            )
        )
    db.flush()
    log.info("locked %d demo products to %s", len(demo_items), DEMO_BRANCH_CODE)


def _seed_staff(db: Session) -> None:
    demo_branch = db.scalars(select(Branch).where(Branch.code == DEMO_BRANCH_CODE)).first()
    db.add_all([
        User(role=UserRole.ADMIN, email=DEMO_ACCOUNTS["admin"]["email"], phone=DEMO_ACCOUNTS["admin"]["phone"],
             full_name=DEMO_ACCOUNTS["admin"]["full_name"], password_hash=hash_password(DEMO_PASSWORD), is_active=True),
        User(role=UserRole.STORE, email=DEMO_ACCOUNTS["store"]["email"], phone=DEMO_ACCOUNTS["store"]["phone"],
             full_name=DEMO_ACCOUNTS["store"]["full_name"], password_hash=hash_password(DEMO_PASSWORD),
             is_active=True, branch_id=demo_branch.id if demo_branch else None),
        User(role=UserRole.CUSTOMER, email=DEMO_ACCOUNTS["customer"]["email"], phone=DEMO_ACCOUNTS["customer"]["phone"],
             full_name=DEMO_ACCOUNTS["customer"]["full_name"], password_hash=hash_password(DEMO_PASSWORD), is_active=True),
        User(role=UserRole.GATE, phone="9000000005", full_name="Exit Gate Desk",
             password_hash=hash_password(DEMO_PASSWORD), is_active=True,
             branch_id=demo_branch.id if demo_branch else None),
        User(role=UserRole.CASHIER, phone="9000000006", full_name="Cash Counter",
             password_hash=hash_password(DEMO_PASSWORD), is_active=True,
             branch_id=demo_branch.id if demo_branch else None),
    ])


def seed_if_empty() -> None:
    """App startup: a fresh database gets exactly one admin login."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        has_admin = db.execute(
            select(func.count(User.id)).where(User.role == UserRole.ADMIN)
        ).scalar_one()
        if has_admin == 0:
            _seed_admin(db)
        else:
            # existing world: heal products seeded before physical specs
            backfill_product_specs(db)
    finally:
        db.close()


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Seed the QuickCart database.")
    parser.add_argument("--demo", action="store_true", help="Seed the full demo world (brands, branches, products, offers, demo accounts).")
    args = parser.parse_args()

    if args.demo:
        from app.db.base import Base

        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed(db, with_products=True)
            print("Demo seed complete. Demo accounts (password scan2go123):")
            print("  customer@scan2go.test / 9000000003")
            print("  store@scan2go.test    / 9000000002")
            print("  admin@scan2go.test    / 9000000001")
        finally:
            db.close()
    else:
        seed_if_empty()
        print("Seed complete. Admin login:", os.environ.get("ADMIN_SEED_PHONE", "9000000001"))