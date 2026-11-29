from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.core.deps import CurrentUser, DbSession, store_staff
from app.core.errors import Conflict, NotFound
from app.models.catalog import Branch, BranchProduct, Product, StockMovement
from app.models.enums import OrderStatus, StockReason, UserRole
from app.models.order import Order, OrderItem
from app.models.user import User
from app.schemas.order import OrderOut
from app.schemas.shop import (
    AdjustStockRequest,
    CashConfirmOut,
    CashConfirmRequest,
    ExitVerifyOut,
    ExitVerifyRequest,
    InventoryOut,
    InventoryRow,
    RestockRequest,
    SalesReport,
    StaffProductCreate,
    TopSeller,
)
from app.services import checkout as checkout_service
from app.services.billing import format_rupees
from app.services.cart import find_branch_product, get_or_create_cart
from app.services.exits import consume_exit_token, exit_code_for
from app.services.catalog import get_product_by_barcode

router = APIRouter(prefix="/api/staff", tags=["staff"])


def _branch(user: User, db) -> Branch:
    if user.role is UserRole.ADMIN:
        raise Conflict("Admin uses the admin dashboard.", code="use_admin_api")
    branch = db.get(Branch, user.branch_id) if user.branch_id else None
    if branch is None:
        raise NotFound("Your account is not linked to a branch.", code="branch_unlinked")
    return branch


@router.get("/inventory", response_model=InventoryOut)
def inventory(
    db: DbSession,
    user: CurrentUser,
    q: str = Query(default="", max_length=64),
    low_only: bool = Query(default=False),
):
    store_staff(user)
    branch = _branch(user, db)

    sold_stmt = (
        select(OrderItem.product_id, func.sum(OrderItem.qty), func.sum(OrderItem.total_paise))
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            Order.branch_id == branch.id,
            Order.status.in_([OrderStatus.PAID, OrderStatus.COMPLETED]),
        )
        .group_by(OrderItem.product_id)
    )
    sold = {row[0]: (int(row[1] or 0), int(row[2] or 0)) for row in db.execute(sold_stmt).all()}

    stmt = (
        select(BranchProduct, Product)
        .join(Product, BranchProduct.product_id == Product.id)
        .where(BranchProduct.branch_id == branch.id)
        .order_by(Product.name)
    )
    rows = list(db.execute(stmt).all())
    if q:
        needle = q.lower()
        rows = [r for r in rows if needle in r[1].name.lower() or needle in r[1].barcode.lower()]

    items: list[InventoryRow] = []
    for bp, p in rows:
        units, revenue = sold.get(p.id, (0, 0))
        is_low = bp.stock_qty <= bp.low_stock_threshold
        if low_only and not is_low:
            continue
        items.append(
            InventoryRow(
                product_id=p.id,
                barcode=p.barcode,
                name=p.name,
                brand=p.brand,
                category=p.category,
                price_paise=bp.price_paise,
                mrp_paise=p.mrp_paise,
                stock_qty=bp.stock_qty,
                low_stock_threshold=bp.low_stock_threshold,
                units_sold=units,
                revenue_paise=revenue,
                is_low=is_low,
                batch_no=bp.batch_no,
                expiry_date=bp.expiry_date.isoformat() if bp.expiry_date else None,
            )
        )

    return InventoryOut(
        branch_id=branch.id,
        branch_name=branch.name,
        items=items,
        total_skus=len(rows),
        total_stock=sum(bp.stock_qty for bp, _ in rows),
        low_stock_count=sum(1 for bp, _ in rows if bp.stock_qty <= bp.low_stock_threshold),
    )


@router.post("/inventory/restock")
def restock(payload: RestockRequest, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    product = get_product_by_barcode(db, payload.barcode)
    if product is None:
        raise NotFound(f"Barcode {payload.barcode} is not in the catalogue.", code="barcode_unknown")

    bp = db.scalars(
        select(BranchProduct).where(
            BranchProduct.branch_id == branch.id, BranchProduct.product_id == product.id
        )
    ).first()

    expiry = None
    if payload.expiry_date:
        expiry = datetime.fromisoformat(payload.expiry_date)

    if bp is None:
        bp = BranchProduct(
            branch_id=branch.id,
            product_id=product.id,
            price_paise=payload.price_paise or product.mrp_paise,
            stock_qty=0,
        )
        db.add(bp)
        db.flush()

    bp.stock_qty += payload.quantity
    if payload.price_paise is not None:
        bp.price_paise = payload.price_paise
    if payload.batch_no:
        bp.batch_no = payload.batch_no
    if expiry:
        bp.expiry_date = expiry

    db.add(
        StockMovement(
            branch_id=branch.id,
            product_id=product.id,
            delta=payload.quantity,
            balance_after=bp.stock_qty,
            reason=StockReason.RESTOCK,
            actor_id=user.id,
            note=(payload.note or "Restock")[:255],
            created_at=datetime.utcnow(),
        )
    )
    db.commit()
    return {
        "ok": True,
        "product": product.name,
        "barcode": product.barcode,
        "stock_qty": bp.stock_qty,
        "price_paise": bp.price_paise,
        "message": f"{product.name}: stock is now {bp.stock_qty}",
    }


@router.post("/products", status_code=201)
def create_product(payload: StaffProductCreate, db: DbSession, user: CurrentUser):
    """Add a product to this store's catalogue and stock it at this branch.

    Store staff do this in the real world: a pallet arrives, the barcode is not
    in the catalogue yet. The product is created against the staff member's own
    supermarket - never another store's - and stocked immediately, so it is
    scannable in the same action. Admin keeps the cross-store endpoints.
    """
    store_staff(user)
    branch = _branch(user, db)

    existing = db.scalars(select(Product).where(Product.barcode == payload.barcode)).first()
    if existing is not None:
        if existing.supermarket_id != branch.store_id:
            # belongs to a rival brand - do not leak another store's catalogue
            raise Conflict(
                "That barcode belongs to another supermarket.",
                code="barcode_other_store",
            )
        product = existing
        created = False
    else:
        product = Product(
            supermarket_id=branch.store_id,
            barcode=payload.barcode,
            name=payload.name,
            brand=payload.brand,
            category=payload.category,
            hsn_code=payload.hsn_code,
            gst_percent=payload.gst_percent,
            unit=payload.unit,
            mrp_paise=payload.mrp_paise,
            image_hue=payload.image_hue,
            is_active=True,
        )
        db.add(product)
        db.flush()
        created = True

    price = payload.price_paise if payload.price_paise is not None else payload.mrp_paise
    bp = db.scalars(
        select(BranchProduct).where(
            BranchProduct.branch_id == branch.id, BranchProduct.product_id == product.id
        )
    ).first()

    if bp is None:
        bp = BranchProduct(
            branch_id=branch.id,
            product_id=product.id,
            price_paise=price,
            stock_qty=payload.stock_qty,
            low_stock_threshold=5,
            batch_no=payload.batch_no,
        )
        db.add(bp)
        added_stock = payload.stock_qty
    else:
        bp.stock_qty += payload.stock_qty
        bp.price_paise = price
        if payload.batch_no:
            bp.batch_no = payload.batch_no
        added_stock = payload.stock_qty

    if added_stock:
        db.add(
            StockMovement(
                branch_id=branch.id,
                product_id=product.id,
                delta=added_stock,
                balance_after=bp.stock_qty,
                reason=StockReason.RESTOCK,
                actor_id=user.id,
                note=(payload.note or "Added at till")[:255],
                created_at=datetime.utcnow(),
            )
        )

    db.commit()
    return {
        "ok": True,
        "created": created,
        "product_id": product.id,
        "name": product.name,
        "barcode": product.barcode,
        "branch_id": branch.id,
        "stock_qty": bp.stock_qty,
        "price_paise": bp.price_paise,
        "message": (
            f"{product.name} added and stocked: {bp.stock_qty} in stock"
            if created
            else f"{product.name} stocked: {bp.stock_qty} in stock"
        ),
    }


@router.post("/inventory/adjust")
def adjust_stock(payload: AdjustStockRequest, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    bp = find_branch_product(db, branch.id, payload.barcode)
    if bp is None:
        raise NotFound("Product is not stocked at this branch.", code="product_not_in_branch")
    new_qty = bp.stock_qty + payload.delta
    if new_qty < 0:
        raise Conflict("Stock cannot go below zero.", code="negative_stock")
    bp.stock_qty = new_qty
    db.add(
        StockMovement(
            branch_id=branch.id,
            product_id=bp.product_id,
            delta=payload.delta,
            balance_after=new_qty,
            reason=StockReason.ADJUSTMENT,
            actor_id=user.id,
            note=(payload.note or "Manual adjustment")[:255],
            created_at=datetime.utcnow(),
        )
    )
    db.commit()
    return {"ok": True, "stock_qty": bp.stock_qty}


@router.get("/top-sellers", response_model=list[TopSeller])
def top_sellers(
    db: DbSession,
    user: CurrentUser,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=10, ge=1, le=50),
):
    store_staff(user)
    branch = _branch(user, db)
    since = datetime.utcnow() - timedelta(days=days)
    rows = db.execute(
        select(OrderItem, Product)
        .join(Order, OrderItem.order_id == Order.id)
        .outerjoin(Product, OrderItem.product_id == Product.id)
        .where(
            Order.branch_id == branch.id,
            Order.status.in_([OrderStatus.PAID, OrderStatus.COMPLETED]),
            Order.paid_at.isnot(None),
            Order.paid_at >= since,
        )
    ).all()

    agg: dict[str, dict] = {}
    for item, product in rows:
        # the catalogue may have been cleared; the line keeps its own snapshot
        key = product.id if product is not None else (item.product_id or item.barcode)
        row = agg.setdefault(
            key,
            {
                "name": product.name if product is not None else item.name,
                "barcode": product.barcode if product is not None else item.barcode,
                "units": 0,
                "revenue": 0,
                "disc": 0,
            },
        )
        row["units"] += item.qty
        row["revenue"] += item.total_paise
        row["disc"] += item.discount_paise

    ranked = sorted(agg.items(), key=lambda kv: (-kv[1]["units"], kv[1]["name"]))
    return [
        TopSeller(
            product_id=pid,
            name=row["name"],
            barcode=row["barcode"],
            units_sold=row["units"],
            revenue_paise=row["revenue"],
            discount_paise=row["disc"],
        )
        for pid, row in ranked[:limit]
    ]


@router.get("/sales", response_model=SalesReport)
def sales_report(
    db: DbSession,
    user: CurrentUser,
    days: int = Query(default=30, ge=1, le=365),
):
    store_staff(user)
    branch = _branch(user, db)
    to_dt = datetime.utcnow()
    from_dt = to_dt - timedelta(days=days)
    orders = db.scalars(
        select(Order).where(
            Order.branch_id == branch.id,
            Order.status.in_([OrderStatus.PAID, OrderStatus.COMPLETED]),
            Order.paid_at.isnot(None),
            Order.paid_at >= from_dt,
        )
    ).all()

    items_count = sum(o.item_count for o in orders)
    units = sum(o.total_qty for o in orders)
    top = top_sellers(db, user, days=days, limit=5)
    return SalesReport(
        branch_id=branch.id,
        branch_name=branch.name,
        from_date=from_dt.date().isoformat(),
        to_date=to_dt.date().isoformat(),
        orders_count=len(orders),
        items_count=units,
        gross_paise=sum(o.subtotal_paise for o in orders),
        discount_paise=sum(o.discount_total_paise for o in orders),
        gst_paise=sum(o.gst_total_paise for o in orders),
        net_paise=sum(o.total_paise for o in orders),
        top_sellers=top,
    )


@router.post("/exit/verify", response_model=ExitVerifyOut)
def verify_exit(payload: ExitVerifyRequest, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    token = consume_exit_token(db, payload.code, user.id, branch.id)
    order = db.get(Order, token.order_id)
    bill = order.bill if order else None
    customer = db.get(User, order.user_id) if order else None
    db.commit()
    return ExitVerifyOut(
        valid=True,
        message="Exit approved",
        order_no=order.order_no if order else None,
        bill_no=bill.bill_no if bill else None,
        total_paise=order.total_paise if order else None,
        item_count=order.item_count if order else None,
        paid_via=order.payment_mode.value if order else None,
        customer_name=customer.full_name if customer else None,
        used_at=token.used_at,
    )


@router.post("/cash/confirm", response_model=CashConfirmOut)
def confirm_cash(payload: CashConfirmRequest, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    order = checkout_service.order_by_no(db, payload.order_no.strip().upper(), branch.id)
    checkout_service.mark_cash_paid(db, order, user, payload.note)
    db.commit()
    db.refresh(order)
    return CashConfirmOut(
        order_no=order.order_no,
        status=order.status.value,
        bill_no=order.bill.bill_no if order.bill else None,
        exit_code=exit_code_for(db, order),
        message="Cash received. Stock updated and exit pass issued.",
    )


@router.get("/orders", response_model=list[OrderOut])
def staff_orders(
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(default=None, pattern="^(pending_payment|paid|cash_pending|completed|cancelled)$"),
    limit: int = Query(default=30, ge=1, le=100),
):
    store_staff(user)
    branch = _branch(user, db)
    orders = checkout_service.branch_orders(db, branch.id, status, limit)
    out: list[OrderOut] = []
    from app.api.routers.checkout import _order_response

    for o in orders:
        item = _order_response(db, o, include_code=False)
        if o.status is OrderStatus.CASH_PENDING:
            item.exit_token = None
        out.append(item)
    return out


@router.get("/pending-cash", response_model=list[OrderOut])
def pending_cash(db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    orders = checkout_service.branch_orders(db, branch.id, OrderStatus.CASH_PENDING.value, 50)
    from app.api.routers.checkout import _order_response

    return [_order_response(db, o, include_code=False) for o in orders]


@router.get("/movements")
def branch_movements(
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(default=12, ge=1, le=100),
):
    store_staff(user)
    branch = _branch(user, db)
    rows = db.scalars(
        select(StockMovement)
        .where(StockMovement.branch_id == branch.id)
        .order_by(StockMovement.created_at.desc())
        .limit(limit)
    ).all()
    products = {p.id: p.name for p in db.scalars(select(Product)).all()}
    return [
        {
            "created_at": r.created_at.isoformat(),
            "product": products.get(r.product_id, "-"),
            "delta": r.delta,
            "balance_after": r.balance_after,
            "reason": r.reason.value,
            "note": r.note,
            "order_id": r.ref_order_id,
        }
        for r in rows
    ]


@router.get("/summary")
def dashboard_summary(db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    low = db.scalars(
        select(BranchProduct)
        .join(Product, BranchProduct.product_id == Product.id)
        .where(
            BranchProduct.branch_id == branch.id,
            BranchProduct.stock_qty <= BranchProduct.low_stock_threshold,
        )
    ).all()
    today = datetime.utcnow().date()
    today_orders = db.scalars(
        select(Order).where(
            Order.branch_id == branch.id,
            Order.status.in_([OrderStatus.PAID, OrderStatus.COMPLETED]),
            Order.paid_at.isnot(None),
        )
    ).all()
    today_orders = [o for o in today_orders if o.paid_at and o.paid_at.date() == today]
    pending_cash = db.scalars(
        select(Order).where(Order.branch_id == branch.id, Order.status == OrderStatus.CASH_PENDING)
    ).all()

    return {
        "branch_name": branch.name,
        "orders_today": len(today_orders),
        "revenue_today_paise": sum(o.total_paise for o in today_orders),
        "pending_cash_count": len(pending_cash),
        "low_stock_count": len(low),
        "revenue_today_display": format_rupees(sum(o.total_paise for o in today_orders)),
    }