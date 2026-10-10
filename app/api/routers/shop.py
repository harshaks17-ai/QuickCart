from __future__ import annotations

from fastapi import APIRouter, Header, Query
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.core.errors import Forbidden, NotFound
from app.models.cart import Cart
from app.models.catalog import Branch, Store
from app.models.enums import CartStatus, UserRole
from app.schemas.shop import (
    AddItemRequest,
    BranchOut,
    CityOut,
    StoreSearchOut,
    CartOut,
    CatalogItemOut,
    OfferChip,
    ProductSearchOut,
    RemoveItemRequest,
    ScanResultOut,
    SelectBranchRequest,
    SetQtyRequest,
    StoreOut,
)
from app.services import cart as cart_service
from app.services.catalog import (
    describe_offer,
    get_product_by_barcode,
    list_active_branches,
    load_offers_for_branch,
    search_products,
)

router = APIRouter(prefix="/api", tags=["shop"])


CITY_STATE = {
    "Bengaluru": "Karnataka", "Mumbai": "Maharashtra", "Delhi": "Delhi",
    "Kolkata": "West Bengal", "Chennai": "Tamil Nadu", "Hyderabad": "Telangana",
    "Pune": "Maharashtra", "Ahmedabad": "Gujarat", "Jaipur": "Rajasthan",
    "Kochi": "Kerala", "Lucknow": "Uttar Pradesh", "Indore": "Madhya Pradesh",
    "Coimbatore": "Tamil Nadu", "Nagpur": "Maharashtra", "Surat": "Gujarat",
    "Chandigarh": "Punjab", "Bhopal": "Madhya Pradesh", "Patna": "Bihar",
    "Vadodara": "Gujarat", "Nashik": "Maharashtra", "Madurai": "Tamil Nadu",
    "Visakhapatnam": "Andhra Pradesh", "Bhubaneswar": "Odisha", "Guwahati": "Assam",
    "Ludhiana": "Punjab", "Agra": "Uttar Pradesh", "Kanpur": "Uttar Pradesh",
    "Thiruvananthapuram": "Kerala", "Mysuru": "Karnataka", "Hubballi": "Karnataka",
    "Gurugram": "Haryana", "Noida": "Uttar Pradesh", "Thane": "Maharashtra",
    "Thrissur": "Kerala", "Guntur": "Andhra Pradesh", "Vijayawada": "Andhra Pradesh",
}

# common Indian shorthand typed into search
CITY_ALIASES = {
    "Bengaluru": ["blr", "bangalore", "bengaluru"],
    "Mumbai": ["mum", "bombay", "bmb"],
    "New Delhi": ["delhi", "ndls", "ncr"],
    "Kolkata": ["kol", "calcutta", "cal"],
    "Chennai": ["chen", "madras"],
    "Hyderabad": ["hyd", "hbd"],
    "Ahmedabad": ["ahd", "amd"],
    "Pune": ["pnq"],
    "Jaipur": ["jai"],
    "Kochi": ["cok", "cochin"],
    "Coimbatore": ["cbe", "coimb"],
    "Chandigarh": ["cha"],
    "Bhubaneswar": ["bbs"],
    "Thiruvananthapuram": ["tvm", "trivandrum"],
    "Vijayawada": ["vja"],
    "Mysuru": ["mys"],
}


def _store_payload(db, store) -> StoreOut:
    branches = db.scalars(
        select(Branch).where(Branch.store_id == store.id).order_by(Branch.city, Branch.name)
    ).all()
    return StoreOut(
        id=store.id,
        name=store.name,
        code=store.code,
        logo_text=store.logo_text,
        tagline=store.tagline,
        accent=store.accent,
        ink=store.ink,
        emblem=store.emblem,
        logo_url=store.logo_url,
        is_active=store.is_active,
        branches=[BranchOut.model_validate(b) for b in branches],
    )


def _city_aliases(name: str) -> set[str]:
    """'Bengaluru' -> blr, bengaluru, bl, beng... so typing 'blr' works."""
    low = name.lower()
    out = {low, low[:3], low[:2]}
    parts = [p for p in low.replace("-", " ").split() if p]
    if len(parts) >= 2:
        out.add(parts[0][:3] + parts[1][:3])
        out.add(parts[0][:3])
    for alias in (CITY_ALIASES.get(name) or []):
        out.add(alias.lower())
    return out


def matches_city(name: str, needle: str) -> bool:
    if needle in name.lower():
        return True
    if needle.startswith(name.lower()[:2]) and len(needle) >= 3:
        return True
    return needle in _city_aliases(name)


@router.get("/cities", response_model=list[CityOut])
def cities(db: DbSession, q: str = Query(default="", max_length=64)):
    """Every city that has a Scan2Go store, with the brands available there."""
    stores = db.scalars(
        select(Store).where(Store.is_active.is_(True)).order_by(Store.name)
    ).all()
    payloads = [_store_payload(db, s) for s in stores]

    grouped: dict[str, list[StoreOut]] = {}
    for p in payloads:
        for b in p.branches:
            if not b.is_active:
                continue
            grouped.setdefault(b.city, [])
            if not any(x.id == p.id for x in grouped[b.city]):
                grouped[b.city].append(p)

    needle = q.strip().lower()
    names = sorted(grouped.keys())
    if needle:
        names = [n for n in names if matches_city(n, needle)]

    out: list[CityOut] = []
    for name in names:
        city_stores = grouped[name]
        branch_count = sum(
            1 for p in city_stores for b in p.branches if b.city == name and b.is_active
        )
        out.append(
            CityOut(
                name=name,
                state=CITY_STATE.get(name, ""),
                store_count=len(city_stores),
                branch_count=branch_count,
                stores=city_stores,
            )
        )
    return out


@router.get("/stores/search", response_model=StoreSearchOut)
def search_stores(db: DbSession, q: str = Query(..., min_length=1, max_length=64)):
    """Type-ahead over city names and brand names."""
    needle = q.strip().lower()
    stores = db.scalars(select(Store).where(Store.is_active.is_(True)).order_by(Store.name)).all()
    payloads = [_store_payload(db, s) for s in stores]

    matched_cities: list[str] = []
    matched_stores: list[StoreOut] = []
    for p in payloads:
        hit = needle in p.name.lower() or needle in (p.code or "").lower() or needle in (p.tagline or "").lower()
        if hit:
            matched_stores.append(p)
        for b in p.branches:
            if matches_city(b.city, needle) and b.city not in matched_cities:
                matched_cities.append(b.city)
    matched_cities.sort()
    return StoreSearchOut(query=q, cities=matched_cities, stores=matched_stores)


@router.get("/stores", response_model=list[StoreOut])
def stores(db: DbSession):
    rows = db.scalars(select(Store).where(Store.is_active.is_(True)).order_by(Store.name)).all()
    return [_store_payload(db, s) for s in rows]


def _customer(user) -> None:
    if user.role is not UserRole.CUSTOMER:
        raise Forbidden("Customer app is for customer accounts.", code="role_forbidden")


def require_cart(db, user, branch_header: str | None = None) -> tuple[Cart, Branch]:
    _customer(user)
    if branch_header:
        branch = cart_service.ensure_branch(db, branch_header)
        cart = cart_service.get_or_create_cart(db, user, branch)
        db.flush()
        return cart, branch

    cart = db.scalars(
        select(Cart)
        .where(Cart.user_id == user.id, Cart.status == CartStatus.ACTIVE)
        .order_by(Cart.updated_at.desc())
    ).first()
    if cart is None:
        raise NotFound("Pick your store branch first.", code="branch_required")
    branch = cart_service.ensure_branch(db, cart.branch_id)
    return cart, branch


# ------------------------------------------------------------------ stores
@router.get("/branches/{branch_id}", response_model=BranchOut)
def branch_detail(branch_id: str, db: DbSession):
    branch = db.get(Branch, branch_id)
    if branch is None or not branch.is_active:
        raise NotFound("Branch not found.", code="branch_missing")
    return BranchOut.model_validate(branch)


@router.get("/offers", response_model=list[OfferChip])
def offers_for_branch(branch_id: str = Query(...), db: DbSession = None):
    specs = load_offers_for_branch(db, branch_id)
    return [
        OfferChip(
            id=s.id,
            name=s.name,
            offer_type=s.offer_type.value,
            detail=describe_offer(s),
            product_ids=sorted(s.product_ids),
        )
        for s in specs
    ]


# -------------------------------------------------------------------- cart
@router.post("/cart/select-branch", response_model=CartOut)
def select_branch(payload: SelectBranchRequest, user: CurrentUser, db: DbSession):
    _customer(user)
    branch = cart_service.ensure_branch(db, payload.branch_id)
    cart = cart_service.get_or_create_cart(db, user, branch)
    db.commit()
    return cart_service.build_cart_response(db, cart)


@router.get("/cart", response_model=CartOut)
def current_cart(user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)):
    cart, _branch = require_cart(db, user, x_branch_id)
    return cart_service.build_cart_response(db, cart)


@router.post("/cart/scan", response_model=ScanResultOut)
def scan(payload: AddItemRequest, user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)):
    cart, branch = require_cart(db, user, x_branch_id)
    result = cart_service.scan_barcode(db, branch, payload.barcode, cart)
    return ScanResultOut(**result)


@router.post("/cart/items", response_model=CartOut)
def add_item(payload: AddItemRequest, user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)):
    cart, _branch = require_cart(db, user, x_branch_id)
    cart_service.add_item(db, cart, payload.barcode, payload.qty)
    db.commit()
    return cart_service.build_cart_response(db, cart)


@router.put("/cart/items/{product_id}", response_model=CartOut)
def update_item(
    product_id: str, payload: SetQtyRequest, user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)
):
    cart, _branch = require_cart(db, user, x_branch_id)
    cart_service.set_qty(db, cart, product_id, payload.qty)
    db.commit()
    return cart_service.build_cart_response(db, cart)


@router.post("/cart/items/remove", response_model=CartOut)
def remove_item(
    payload: RemoveItemRequest, user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)
):
    cart, _branch = require_cart(db, user, x_branch_id)
    target = payload.product_id
    if not target and payload.barcode:
        product = get_product_by_barcode(db, payload.barcode)
        target = product.id if product else None
    if not target:
        raise NotFound("Tell us which item to remove.", code="item_required")
    cart_service.remove_item(db, cart, target)
    db.commit()
    return cart_service.build_cart_response(db, cart)


@router.delete("/cart", response_model=CartOut)
def clear_cart(user: CurrentUser, db: DbSession, x_branch_id: str | None = Header(default=None)):
    cart, _branch = require_cart(db, user, x_branch_id)
    cart_service.clear_cart(db, cart)
    db.commit()
    return cart_service.build_cart_response(db, cart)


# ----------------------------------------------------------------- catalog
@router.get("/products/search", response_model=ProductSearchOut)
def search(
    user: CurrentUser,
    db: DbSession,
    q: str = Query(default="", max_length=64),
    branch_id: str = Query(...),
    limit: int = Query(default=20, ge=1, le=50),
):
    _customer(user)
    cart_service.ensure_branch(db, branch_id)
    rows = search_products(db, branch_id, q, limit)
    return ProductSearchOut(
        query=q,
        items=[
            CatalogItemOut(
                product_id=p.id,
                barcode=p.barcode,
                name=p.name,
                brand=p.brand,
                category=p.category,
                unit=p.unit,
                price_paise=bp.price_paise,
                mrp_paise=p.mrp_paise,
                stock_qty=bp.stock_qty,
                gst_percent=p.gst_percent,
            )
            for bp, p in rows
        ],
    )