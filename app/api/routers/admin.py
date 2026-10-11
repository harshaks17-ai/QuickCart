from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, or_, select, update

from app.core.deps import CurrentUser, DbSession, admin_only
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.security import hash_password
from app.models.catalog import Branch, BranchProduct, Product, StockMovement, Store
from app.models.enums import CartStatus, OrderStatus, StockReason, UserRole
from app.models.offer import Offer, OfferProduct
from app.models.order import Order, OrderItem
from app.models.user import RefreshToken, User
from app.schemas.admin import (
    AdminOverview,
    AdminUserList,
    BranchCreate,
    OfferCreate,
    OfferOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    StoreCreate,
    UserAdminOut,
    UserAdminUpdate,
)
from app.schemas.shop import BranchOut, SalesReport, StoreOut, TopSeller
from app.services.catalog import offer_products

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_only)])


@router.get("/overview", response_model=AdminOverview)
def overview(db: DbSession):
    now = datetime.utcnow()
    today = now.date()

    def count(model, *where):
        stmt = select(func.count()).select_from(model)
        if where:
            stmt = stmt.where(*where)
        return int(db.execute(stmt).scalar_one())

    paid_status = [OrderStatus.PAID, OrderStatus.COMPLETED]
    today_orders = db.scalars(select(Order).where(Order.status.in_(paid_status))).all()
    today_orders = [o for o in today_orders if o.paid_at and o.paid_at.date() == today]
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_orders = db.scalars(select(Order).where(Order.status.in_(paid_status))).all()
    month_orders = [o for o in month_orders if o.paid_at and o.paid_at >= month_start]

    low_stock = db.execute(
        select(func.count())
        .select_from(BranchProduct)
        .where(BranchProduct.stock_qty <= BranchProduct.low_stock_threshold)
    ).scalar_one()

    return AdminOverview(
        customers_total=count(User, User.role == UserRole.CUSTOMER),
        customers_active=count(User, User.role == UserRole.CUSTOMER, User.is_active.is_(True)),
        stores_total=count(Store),
        branches_total=count(Branch),
        staff_total=count(User, User.role == UserRole.STORE),
        products_total=count(Product),
        orders_total=count(Order),
        orders_today=len(today_orders),
        revenue_today_paise=sum(o.total_paise for o in today_orders),
        revenue_month_paise=sum(o.total_paise for o in month_orders),
        pending_cash_orders=count(Order, Order.status == OrderStatus.CASH_PENDING),
        low_stock_items=int(low_stock),
    )


# ------------------------------------------------------------------- users
@router.get("/users", response_model=AdminUserList)
def list_users(
    db: DbSession,
    role: str | None = Query(default=None, pattern="^(customer|store|admin)$"),
    q: str = Query(default="", max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == UserRole(role))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.full_name).like(like),
                func.lower(User.phone).like(like),
                func.lower(func.coalesce(User.email, "")).like(like),
            )
        )
    rows = list(db.scalars(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)).all())
    total = len(list(db.scalars(stmt).all()))
    out: list[UserAdminOut] = []
    for row in rows:
        branch = db.get(Branch, row.branch_id) if row.branch_id else None
        item = UserAdminOut.model_validate(row)
        item.branch_name = branch.name if branch else None
        out.append(item)
    return AdminUserList(users=out, total=total)


@router.patch("/users/{user_id}", response_model=UserAdminOut)
def update_user(user_id: str, payload: UserAdminUpdate, db: DbSession, actor: CurrentUser):
    target = db.get(User, user_id)
    if target is None:
        raise NotFound("User not found.", code="user_missing")
    if target.id == actor.id and payload.is_active is False:
        raise Conflict("You cannot deactivate your own account.", code="self_deactivate")
    if payload.full_name is not None:
        target.full_name = payload.full_name
    if payload.password is not None:
        target.password_hash = hash_password(payload.password)
    if payload.branch_id is not None:
        branch = db.get(Branch, payload.branch_id)
        if branch is None:
            raise NotFound("Branch not found.", code="branch_missing")
        target.branch_id = branch.id
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=datetime.utcnow())
            )
    db.commit()
    db.refresh(target)
    branch = db.get(Branch, target.branch_id) if target.branch_id else None
    item = UserAdminOut.model_validate(target)
    item.branch_name = branch.name if branch else None
    return item


# ------------------------------------------------------------------ stores
@router.get("/stores", response_model=list[StoreOut])
def list_stores(db: DbSession):
    rows = db.scalars(select(Store).order_by(Store.name)).all()
    out: list[StoreOut] = []
    for store in rows:
        branches = db.scalars(select(Branch).where(Branch.store_id == store.id)).all()
        out.append(
StoreOut(
                id=store.id,
                tagline=store.tagline,
                accent=store.accent,
                ink=store.ink,
                name=store.name,
                code=store.code,
                logo_text=store.logo_text,
                is_active=store.is_active,
                branches=[BranchOut.model_validate(b) for b in branches],
            )
        )
    return out


@router.post("/stores", response_model=StoreOut, status_code=201)
def create_store(payload: StoreCreate, db: DbSession):
    if db.scalars(select(Store).where(Store.code == payload.code)).first():
        raise Conflict("Store code already used.", code="code_taken")
    store = Store(**payload.model_dump())
    db.add(store)
    db.commit()
    return StoreOut(id=store.id, name=store.name, code=store.code, logo_text=store.logo_text,
                    tagline=store.tagline, accent=store.accent, ink=store.ink, is_active=True, branches=[])


@router.patch("/stores/{store_id}")
def update_store(store_id: str, payload: dict, db: DbSession):
    store = db.get(Store, store_id)
    if store is None:
        raise NotFound("Store not found.", code="store_missing")
    if "is_active" in payload:
        store.is_active = bool(payload["is_active"])
    if payload.get("name"):
        store.name = str(payload["name"])[:120]
    if "tagline" in payload:
        store.tagline = str(payload["tagline"] or "")[:120]
    if "logo_url" in payload:
        raw = str(payload["logo_url"] or "").strip()
        if raw and not (raw.startswith("http://") or raw.startswith("https://") or raw.startswith("/")):
            raise ValidationFailed("Logo must be an http(s) URL or a path that starts with /.")
        store.logo_url = raw or None
    db.commit()
    return {"ok": True, "is_active": store.is_active, "logo_url": store.logo_url}


@router.post("/branches", response_model=BranchOut, status_code=201)
def create_branch(payload: BranchCreate, db: DbSession):
    store = db.get(Store, payload.store_id)
    if store is None:
        raise NotFound("Store not found.", code="store_missing")
    if db.scalars(select(Branch).where(Branch.code == payload.code)).first():
        raise Conflict("Branch code already used.", code="code_taken")
    branch = Branch(store_id=store.id, **{k: v for k, v in payload.model_dump().items() if k != "store_id"})
    db.add(branch)
    db.commit()
    return BranchOut.model_validate(branch)


@router.patch("/branches/{branch_id}")
def update_branch(branch_id: str, payload: dict, db: DbSession):
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise NotFound("Branch not found.", code="branch_missing")
    if "is_active" in payload:
        branch.is_active = bool(payload["is_active"])
    for field in ("name", "address", "city", "pincode", "phone", "gstin"):
        if payload.get(field) is not None:
            setattr(branch, field, str(payload[field]))
    db.commit()
    return {"ok": True, "is_active": branch.is_active}


# --------------------------------------------------------------- catalogue
@router.get("/products", response_model=list[ProductOut])
def list_products(
    db: DbSession,
    q: str = Query(default="", max_length=64),
    supermarket_id: str | None = None,
    limit: int = Query(default=300, ge=1, le=1000),
):
    stmt = select(Product).join(Store, Product.supermarket_id == Store.id).order_by(Store.name, Product.name)
    if supermarket_id:
        stmt = stmt.where(Product.supermarket_id == supermarket_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Product.name).like(like), Product.barcode.like(q)))
    rows = db.scalars(stmt).all()
    names = {s.id: s.name for s in db.scalars(select(Store)).all()}
    return [
        ProductOut(
            id=p.id, supermarket_id=p.supermarket_id, barcode=p.barcode, name=p.name, brand=p.brand,
            category=p.category, hsn_code=p.hsn_code, gst_percent=p.gst_percent, unit=p.unit,
            mrp_paise=p.mrp_paise, image_hue=p.image_hue, is_active=p.is_active,
            supermarket_name=names.get(p.supermarket_id),
        )
        for p in rows
    ]


@router.post("/products", status_code=201)
def create_product(payload: ProductCreate, db: DbSession):
    store = db.get(Store, payload.supermarket_id) if payload.supermarket_id else None
    if store is None:
        raise NotFound("Pick the supermarket this product belongs to.", code="supermarket_missing")
    if db.scalars(select(Product).where(Product.barcode == payload.barcode)).first():
        raise Conflict("Barcode already exists in the catalogue.", code="barcode_taken")
    data = payload.model_dump()
    data.pop("supermarket_id", None)
    product = Product(supermarket_id=store.id, **data)
    db.add(product)
    db.commit()
    return {"ok": True, "product_id": product.id, "barcode": product.barcode, "supermarket": store.name}


@router.patch("/products/{product_id}")
def update_product(product_id: str, payload: ProductUpdate, db: DbSession):
    product = db.get(Product, product_id)
    if product is None:
        raise NotFound("Product not found.", code="product_missing")
    for key, value in payload.model_dump(exclude_none=True).items():
        setattr(product, key, value)
    db.commit()
    return {"ok": True}


@router.post("/products/{product_id}/list", status_code=201)
def list_product_at_branch(product_id: str, payload: dict, db: DbSession):
    """The supermarket dashboard stocks an item at one of its own branches."""
    product = db.get(Product, product_id)
    branch = db.get(Branch, payload.get("branch_id")) if payload.get("branch_id") else None
    if product is None:
        raise NotFound("Product not found.", code="product_missing")
    if branch is None:
        raise NotFound("Branch not found.", code="branch_missing")
    if branch.store_id != product.supermarket_id:
        raise Conflict("That branch belongs to another supermarket.", code="wrong_supermarket")
    price = int(payload.get("price_paise", product.mrp_paise))
    qty = int(payload.get("stock_qty", 0))
    bp = db.scalars(
        select(BranchProduct).where(BranchProduct.branch_id == branch.id, BranchProduct.product_id == product.id)
    ).first()
    if bp is None:
        bp = BranchProduct(branch_id=branch.id, product_id=product.id, price_paise=price, stock_qty=qty)
        db.add(bp)
    else:
        bp.price_paise = price
        bp.stock_qty += qty
    db.commit()
    return {"ok": True, "branch_id": branch.id, "price_paise": bp.price_paise, "stock_qty": bp.stock_qty}


# ------------------------------------------------------------------ offers
@router.get("/offers", response_model=list[OfferOut])
def list_offers(db: DbSession):
    rows = db.scalars(select(Offer).order_by(Offer.priority, Offer.name)).all()
    out: list[OfferOut] = []
    for offer in rows:
        item = OfferOut.model_validate(offer)
        item.offer_type = offer.offer_type.value
        item.product_ids = offer_products(db, offer.id)
        out.append(item)
    return out


@router.post("/offers", response_model=OfferOut, status_code=201)
def create_offer(payload: OfferCreate, db: DbSession):
    data = payload.model_dump()
    product_ids = data.pop("product_ids")
    found = db.scalars(select(Product).where(Product.id.in_(product_ids))).all()
    if len(found) != len(set(product_ids)):
        raise NotFound("One or more products not found.", code="product_missing")

    offer = Offer(**data)
    db.add(offer)
    db.flush()
    for pid in dict.fromkeys(product_ids):
        db.add(OfferProduct(offer_id=offer.id, product_id=pid))
    db.commit()
    db.refresh(offer)
    item = OfferOut.model_validate(offer)
    item.offer_type = offer.offer_type.value
    item.product_ids = list(dict.fromkeys(product_ids))
    return item


@router.patch("/offers/{offer_id}", response_model=OfferOut)
def update_offer(offer_id: str, payload: OfferCreate, db: DbSession):
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise NotFound("Offer not found.", code="offer_missing")
    data = payload.model_dump()
    product_ids = data.pop("product_ids")
    for key, value in data.items():
        setattr(offer, key, value)
    db.execute(delete(OfferProduct).where(OfferProduct.offer_id == offer.id))
    for pid in dict.fromkeys(product_ids):
        db.add(OfferProduct(offer_id=offer.id, product_id=pid))
    db.commit()
    db.refresh(offer)
    item = OfferOut.model_validate(offer)
    item.offer_type = offer.offer_type.value
    item.product_ids = list(dict.fromkeys(product_ids))
    return item


# ----------------------------------------------------------------- reports
@router.get("/reports/sales", response_model=list[SalesReport])
def global_sales(db: DbSession, days: int = Query(default=30, ge=1, le=365)):
    from datetime import timedelta

    from_dt = datetime.utcnow() - timedelta(days=days)
    branches = db.scalars(select(Branch)).all()
    paid_status = [OrderStatus.PAID, OrderStatus.COMPLETED]
    reports: list[SalesReport] = []
    for branch in branches:
        orders = db.scalars(
            select(Order).where(
                Order.branch_id == branch.id,
                Order.status.in_(paid_status),
                Order.paid_at.isnot(None),
                Order.paid_at >= from_dt,
            )
        ).all()
        agg: dict[str, dict] = {}
        for order in orders:
            for item in order.items:
                # key on the barcode when the catalogue row is gone
                row = agg.setdefault(
                    item.product_id or f"bc:{item.barcode}",
                    {"name": item.name, "barcode": item.barcode, "units": 0, "revenue": 0, "disc": 0},
                )
                row["units"] += item.qty
                row["revenue"] += item.total_paise
                row["disc"] += item.discount_paise
        ranked = sorted(agg.items(), key=lambda kv: (-kv[1]["units"], kv[1]["name"]))[:5]
        reports.append(
            SalesReport(
                branch_id=branch.id,
                branch_name=branch.name,
                from_date=from_dt.date().isoformat(),
                to_date=datetime.utcnow().date().isoformat(),
                orders_count=len(orders),
                items_count=sum(o.total_qty for o in orders),
                gross_paise=sum(o.subtotal_paise for o in orders),
                discount_paise=sum(o.discount_total_paise for o in orders),
                gst_paise=sum(o.gst_total_paise for o in orders),
                net_paise=sum(o.total_paise for o in orders),
                top_sellers=[
                    TopSeller(
                        product_id=pid,
                        name=r["name"],
                        barcode=r["barcode"],
                        units_sold=r["units"],
                        revenue_paise=r["revenue"],
                        discount_paise=r["disc"],
                    )
                    for pid, r in ranked
                ],
            )
        )
    return reports


@router.post("/verify/sweep")
def run_verification_sweep(db: DbSession):
    from app.services.verify_worker import verify_once

    return verify_once()


@router.post("/cleanup/carts")
def cleanup_carts(db: DbSession):
    from datetime import timedelta

    cutoff = datetime.utcnow() - timedelta(hours=12)
    result = db.execute(
        update(Cart)
        .where(Cart.status == CartStatus.ACTIVE, Cart.updated_at < cutoff)
        .values(status=CartStatus.ABANDONED)
    )
    db.commit()
    return {"abandoned": result.rowcount or 0}


@router.get("/stock-movements")
def stock_movements(
    db: DbSession,
    branch_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    stmt = select(StockMovement).order_by(StockMovement.created_at.desc()).limit(limit)
    if branch_id:
        stmt = stmt.where(StockMovement.branch_id == branch_id)
    rows = db.scalars(stmt).all()
    products = {p.id: p for p in db.scalars(select(Product)).all()}
    return [
        {
            "created_at": r.created_at.isoformat(),
            "branch_id": r.branch_id,
            "product": products.get(r.product_id).name if r.product_id in products else "-",
            "delta": r.delta,
            "balance_after": r.balance_after,
            "reason": r.reason.value,
            "note": r.note,
            "order_id": r.ref_order_id,
        }
        for r in rows
    ]