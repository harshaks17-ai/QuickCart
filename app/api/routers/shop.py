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
@router.get("/stores", response_model=list[StoreOut])
def stores(db: DbSession):
    branches = list_active_branches(db)
    grouped: dict[str, StoreOut] = {}
    order: list[str] = []
    for b in branches:
        store = db.get(Store, b.store_id)
        if store is None:
            continue
        if store.id not in grouped:
            grouped[store.id] = StoreOut(
                id=store.id,
                name=store.name,
                code=store.code,
                logo_text=store.logo_text,
                is_active=store.is_active,
                branches=[],
            )
            order.append(store.id)
        grouped[store.id].branches.append(BranchOut.model_validate(b))
    return [grouped[i] for i in order]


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