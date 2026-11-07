from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import func, or_, select, update

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession, admin_only
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.data import places
from app.core.security import hash_password
from app.models.catalog import Branch, BranchProduct, Product, StockMovement, Store
from app.models.enums import CartStatus, OrderStatus, UserRole
from app.models.offer import Offer, OfferProduct
from app.models.order import Order, OrderItem
from app.models.user import RefreshToken, User
from app.schemas.admin import (
    AdminOverview,
    AdminUserList,
    BranchCreate,
    LogoUploadOut,
    LoginOut,
    OfferOut,
    StoreProductRequest,
    StaffCreate,
    StoreOutBrief,
    SupermarketCreatedOut,
    SupermarketCreate,
    UserAdminOut,
    UserAdminUpdate,
)
from app.schemas.shop import BranchOut, SalesReport, StoreOut, TopSeller

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_only)])

# The store console owns the catalogue and offers now; the admin's job is to
# bring supermarkets into existence and keep the network healthy.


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


# ------------------------------------------------------------------- offers (read-only view of the network catalogue)
@router.get("/offers", response_model=list[OfferOut])
def list_offers(db: DbSession):
    rows = db.scalars(select(Offer).order_by(Offer.priority, Offer.name)).all()
    out: list[OfferOut] = []
    for o in rows:
        item = OfferOut.model_validate(o)
        item.offer_type = o.offer_type.value
        item.product_ids = list(
            db.scalars(select(OfferProduct.product_id).where(OfferProduct.offer_id == o.id)).all()
        )
        out.append(item)
    return out


# ------------------------------------------------------------------- users
@router.get("/users", response_model=AdminUserList)
def list_users(
    db: DbSession,
    role: str | None = Query(default=None, pattern="^(customer|store|admin|gate|cashier)$"),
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
def _store_payload(db, store: Store) -> StoreOut:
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


@router.get("/stores", response_model=list[StoreOut])
def list_stores(db: DbSession):
    rows = db.scalars(select(Store).order_by(Store.name)).all()
    return [_store_payload(db, store) for store in rows]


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
    db.commit()
    return {"ok": True, "is_active": store.is_active}


@router.post("/branches", response_model=BranchOut, status_code=201)
def create_branch(payload: BranchCreate, db: DbSession):
    """One more physical branch of an existing supermarket."""
    store = db.get(Store, payload.store_id)
    if store is None:
        raise NotFound("Store not found.", code="store_missing")
    code = payload.code.strip().upper()
    if db.scalars(select(Branch).where(Branch.code == code)).first():
        raise Conflict(f"Branch code {code} is already used.", code="code_taken")
    canonical, _ = places.resolve(payload.city)
    branch = Branch(
        store_id=store.id,
        name=payload.name.strip(),
        code=code,
        address=payload.address.strip(),
        city=canonical or payload.city.strip(),
        pincode=payload.pincode.strip(),
        phone=payload.phone.strip(),
        gstin=payload.gstin.strip(),
        counter_count=max(1, payload.counter_count or 1),
    )
    db.add(branch)
    db.commit()
    db.refresh(branch)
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


# ------------------------------------------------------------------ uploads
def _sniff_image(data: bytes) -> str | None:
    """Return the extension if the bytes really are png/jpeg/webp, else None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and len(data) >= 12 and data[8:12] == b"WEBP":
        return ".webp"
    return None


@router.post("/uploads/logo", response_model=LogoUploadOut)
def upload_logo(file: UploadFile = File(...)):
    """Accept a store logo image and return the public URL it will live at."""
    data = file.file.read(settings.max_logo_bytes + 1)
    if len(data) > settings.max_logo_bytes:
        raise ValidationFailed("Logo must be 2 MB or smaller.")
    if not data:
        raise ValidationFailed("Choose a logo file first.")
    ext = _sniff_image(data)
    if ext is None:
        raise ValidationFailed("Only PNG, JPG or WebP images are accepted.")
    name = f"{uuid.uuid4().hex[:16]}{ext}"
    path = settings.logos_dir / name
    path.write_bytes(data)
    return LogoUploadOut(url=f"/logos/{name}")


# ------------------------------------------------------- new supermarket
def _new_login(
    db,
    role: UserRole,
    full_name: str,
    phone: str | None,
    email: str | None,
    password: str,
    branch_id: str,
) -> User:
    if phone and db.scalars(select(User).where(User.phone == phone)).first():
        raise Conflict("That mobile number already has an account.", code="phone_taken")
    if email and db.scalars(select(User).where(User.email == email)).first():
        raise Conflict("That email already has an account.", code="email_taken")
    user = User(
        role=role,
        email=email,
        phone=phone,
        full_name=full_name,
        password_hash=hash_password(password),
        is_active=True,
        branch_id=branch_id,
    )
    db.add(user)
    return user


@router.post("/supermarkets", response_model=SupermarketCreatedOut, status_code=201)
def create_supermarket(payload: SupermarketCreate, db: DbSession):
    """Create a supermarket with its branches and its dashboard login(s).

    The main login from the form lands on the first branch. Other branches may
    carry their own staff mobile — they get a login with the same password.
    """
    if db.scalars(select(Store).where(Store.code == payload.code.upper())).first():
        raise Conflict("This short code is already used by another supermarket.", code="code_taken")
    branch_codes = {b.code.upper() for b in payload.branches}
    if len(branch_codes) != len(payload.branches):
        raise ValidationFailed("Two branches in this form share the same short code.")
    clash = db.scalars(select(Branch).where(Branch.code.in_(branch_codes))).first()
    if clash is not None:
        raise Conflict(f"Branch code {clash.code} is already used.", code="code_taken")

    store = Store(
        name=payload.name.strip(),
        code=payload.code.upper(),
        logo_text=(payload.logo_text or payload.name[:2]).strip().upper(),
        tagline=payload.tagline.strip(),
        accent=payload.accent,
        ink=payload.ink,
        emblem=payload.emblem,
        logo_url=payload.logo_url,
    )
    db.add(store)
    db.flush()

    logins: list[LoginOut] = []
    main_branch = None
    for i, spec in enumerate(payload.branches):
        branch = Branch(
            store_id=store.id,
            name=spec.name.strip(),
            code=spec.code.upper(),
            address=spec.address.strip(),
            city=(places.resolve(spec.city)[0] or spec.city.strip()),
            pincode=spec.pincode.strip(),
            phone=spec.phone.strip(),
            gstin=spec.gstin.strip(),
            counter_count=1,
        )
        db.add(branch)
        db.flush()
        extra_email = (spec.staff_email or "").strip().lower() or None
        if i == 0:
            login = _new_login(
                db, UserRole.STORE,
                payload.login.full_name.strip(),
                payload.login.phone,
                payload.login.email,
                payload.login.password,
                branch.id,
            )
            logins.append(
                LoginOut(full_name=login.full_name, phone=login.phone, email=login.email, branch=branch.name)
            )
        elif spec.staff_phone:
            login = _new_login(
                db, UserRole.STORE,
                f"{spec.name.strip()} Staff",
                spec.staff_phone,
                extra_email,
                payload.login.password,
                branch.id,
            )
            logins.append(
                LoginOut(full_name=login.full_name, phone=login.phone, email=login.email, branch=branch.name)
            )

    db.commit()
    return SupermarketCreatedOut(
        store=StoreOutBrief(id=store.id, name=store.name, code=store.code, logo_url=store.logo_url),
        branch_count=len(payload.branches),
        logins=logins,
    )


@router.post("/staff", response_model=LoginOut, status_code=201)
def create_staff_login(payload: StaffCreate, db: DbSession):
    """One more branch login: store staff, exit gate, or cash counter."""
    branch = db.get(Branch, payload.branch_id)
    if branch is None:
        raise NotFound("Branch not found.", code="branch_missing")
    user = _new_login(
        db, UserRole(payload.role),
        payload.full_name.strip(),
        payload.phone,
        (payload.email or "").strip().lower() or None,
        payload.password,
        branch.id,
    )
    db.commit()
    return LoginOut(full_name=user.full_name, phone=user.phone, email=user.email, branch=branch.name, role=user.role.value)


# ----------------------------------------------------------------- reports
@router.get("/reports/sales", response_model=list[SalesReport])
def global_sales(db: DbSession, days: int = Query(default=30, ge=1, le=365)):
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
    from app.models.cart import Cart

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
