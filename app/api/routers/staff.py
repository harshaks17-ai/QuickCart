from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import delete, func, or_, select

from app.core.deps import CurrentUser, DbSession, cashier_staff, gate_staff, store_staff
from app.core.errors import AppError, Conflict, NotFound
from app.models.catalog import Branch, BranchProduct, Product, StockMovement
from app.models.enums import ExitTokenStatus, OrderStatus, StockReason, UserRole
from app.models.offer import Offer, OfferProduct
from app.models.order import Order, OrderItem
from app.models.user import User
from app.schemas.admin import OfferCreate, OfferOut, StoreProductRequest
from app.schemas.order import OrderOut
from app.services.catalog import offer_products
from app.schemas.shop import (
    AdjustStockRequest,
    CashConfirmOut,
    CashConfirmRequest,
    CashLookupOut,
    ExitHistoryRow,
    ExitVerifyOut,
    ExitVerifyRequest,
    InventoryOut,
    InventoryRow,
    RestockRequest,
    SalesReport,
    TopSeller,
)
from app.services import checkout as checkout_service
from app.services.billing import format_rupees
from app.services.cart import find_branch_product, get_or_create_cart
from app.services.exits import consume_exit_token, exit_code_for, resolve_exit_token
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
                weight_g=p.weight_g,
                batch_no=bp.batch_no,
                manufactured_date=bp.manufactured_date.isoformat() if bp.manufactured_date else None,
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
    if payload.weight_g is not None:
        product.weight_g = payload.weight_g
    if payload.batch_no:
        bp.batch_no = payload.batch_no
    if payload.manufactured_date:
        try:
            bp.manufactured_date = datetime.fromisoformat(payload.manufactured_date)
        except ValueError:
            pass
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


def _exit_payload(order: Order | None) -> dict:
    """Everything the gate desk needs about one order, as plain data."""
    if order is None:
        return {}
    bill = order.bill
    customer = order.user
    return {
        "order_no": order.order_no,
        "bill_no": bill.bill_no if bill else None,
        "customer_name": customer.full_name if customer else None,
        "paid_via": order.payment_mode.value,
        "item_count": order.item_count,
        "total_qty": order.total_qty,
        "total_paise": order.total_paise,
        "items": [
            {
                "name": i.name, "barcode": i.barcode, "qty": i.qty,
                "unit_price_paise": i.unit_price_paise, "total_paise": i.total_paise,
            }
            for i in order.items
        ],
    }


@router.post("/exit/verify", response_model=ExitVerifyOut)
def verify_exit(payload: ExitVerifyRequest, db: DbSession, user: CurrentUser):
    gate_staff(user)
    branch = _branch(user, db)

    # Look the pass up first: a pass that was already scanned or has expired
    # still belongs to a real basket, and the gate must see what the customer
    # is carrying. The scan itself is decided afterwards.
    known = resolve_exit_token(db, payload.code)
    order = db.get(Order, known.order_id) if known is not None else None
    details = _exit_payload(order)

    try:
        token = consume_exit_token(db, payload.code, user.id, branch.id)
    except AppError as exc:
        # keep the basket attached to the refusal so the desk still has it
        exc.details = details or None
        raise

    bill = order.bill if order else None
    customer = db.get(User, order.user_id) if order else None
    items = [
        {
            "name": i.name, "barcode": i.barcode, "qty": i.qty,
            "unit_price_paise": i.unit_price_paise, "total_paise": i.total_paise,
        }
        for i in (order.items if order else [])
    ]
    db.commit()
    return ExitVerifyOut(
        valid=True,
        message="Exit approved",
        order_no=order.order_no if order else None,
        bill_no=bill.bill_no if bill else None,
        total_paise=order.total_paise if order else None,
        item_count=order.item_count if order else None,
        total_qty=order.total_qty if order else None,
        paid_via=order.payment_mode.value if order else None,
        customer_name=customer.full_name if customer else None,
        items=items,
        used_at=token.used_at,
    )


@router.get("/exit/history", response_model=list[ExitHistoryRow])
def exit_history(db: DbSession, user: CurrentUser, limit: int = Query(default=30, ge=1, le=100)):
    """Recently approved exits at this branch, newest first."""
    gate_staff(user)
    branch = _branch(user, db)
    from app.models.order import ExitToken

    tokens = db.scalars(
        select(ExitToken)
        .where(ExitToken.branch_id == branch.id, ExitToken.status == ExitTokenStatus.USED)
        .order_by(ExitToken.used_at.desc())
        .limit(limit)
    ).all()
    out: list[ExitHistoryRow] = []
    for token in tokens:
        order = db.get(Order, token.order_id)
        if order is None:
            continue
        customer = db.get(User, order.user_id)
        out.append(
            ExitHistoryRow(
                order_no=order.order_no,
                bill_no=order.bill.bill_no if order.bill else None,
                customer_name=customer.full_name if customer else None,
                item_count=order.item_count,
                total_paise=order.total_paise,
                paid_via=order.payment_mode.value,
                used_at=token.used_at,
            )
        )
    return out


def _resolve_order(db, branch: Branch, order_no: str | None, bill_no: str | None) -> Order:
    if bill_no:
        from app.models.order import Bill

        bill = db.scalars(select(Bill).where(Bill.bill_no == bill_no.strip().upper())).first()
        if bill is None:
            raise NotFound("No bill with that number.", code="bill_missing")
        order = db.get(Order, bill.order_id)
        if order is None or order.branch_id != branch.id:
            raise NotFound("That bill belongs to another branch.", code="order_missing")
        return order
    return checkout_service.order_by_no(db, (order_no or "").strip().upper(), branch.id)


@router.get("/cash/lookup", response_model=CashLookupOut)
def cash_lookup(
    db: DbSession,
    user: CurrentUser,
    order_no: str | None = Query(default=None, max_length=32),
    bill_no: str | None = Query(default=None, max_length=32),
):
    """Bill details after the cashier scans or types the customer's bill."""
    cashier_staff(user)
    branch = _branch(user, db)
    if not order_no and not bill_no:
        raise NotFound("Give the order number or the bill number.", code="lookup_required")
    order = _resolve_order(db, branch, order_no, bill_no)
    customer = db.get(User, order.user_id)
    return CashLookupOut(
        order_id=order.id,
        order_no=order.order_no,
        status=order.status.value,
        bill_no=order.bill.bill_no if order.bill else None,
        customer_name=customer.full_name if customer else "Guest",
        customer_phone=customer.phone if customer else None,
        items=[
            {
                "name": i.name, "barcode": i.barcode, "qty": i.qty,
                "unit_price_paise": i.unit_price_paise, "total_paise": i.total_paise,
            }
            for i in order.items
        ],
        item_count=order.item_count,
        total_qty=order.total_qty,
        subtotal_paise=order.subtotal_paise,
        discount_total_paise=order.discount_total_paise,
        gst_total_paise=order.gst_total_paise,
        total_paise=order.total_paise,
        paid_at=order.paid_at,
    )


@router.post("/cash/confirm", response_model=CashConfirmOut)
def confirm_cash(payload: CashConfirmRequest, db: DbSession, user: CurrentUser):
    cashier_staff(user)
    branch = _branch(user, db)
    order = _resolve_order(db, branch, payload.order_no, payload.bill_no)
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
    cashier_staff(user)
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


# ------------------------------------------------------------------ offers
# The supermarket runs its own offers: every offer the store console makes is
# locked to the branch the staff member sits at, so a campaign never bleeds
# into another branch of the same brand.
def _offer_out(db, offer: Offer) -> OfferOut:
    item = OfferOut.model_validate(offer)
    item.offer_type = offer.offer_type.value
    item.product_ids = offer_products(db, offer.id)
    return item


def _stocked_ids(db, branch_id: str, wanted: list[str]) -> set[str]:
    ids = list(dict.fromkeys(wanted))
    rows = db.scalars(
        select(BranchProduct.product_id).where(
            BranchProduct.branch_id == branch_id, BranchProduct.product_id.in_(ids)
        )
    ).all()
    return set(rows)


@router.get("/offers", response_model=list[OfferOut])
def branch_offers(db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    rows = db.scalars(
        select(Offer)
        .where(or_(Offer.branch_id.is_(None), Offer.branch_id == branch.id))
        .order_by(Offer.priority, Offer.name)
    ).all()
    return [_offer_out(db, o) for o in rows]


@router.post("/offers", response_model=OfferOut, status_code=201)
def create_branch_offer(payload: OfferCreate, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    missing = set(payload.product_ids) - _stocked_ids(db, branch.id, payload.product_ids)
    if missing:
        raise NotFound("Every offer item must be stocked at your branch.", code="product_missing")
    data = payload.model_dump()
    data.pop("product_ids")
    data["branch_id"] = branch.id  # offers made here are never network-wide
    offer = Offer(**data)
    db.add(offer)
    db.flush()
    for pid in dict.fromkeys(payload.product_ids):
        db.add(OfferProduct(offer_id=offer.id, product_id=pid))
    db.commit()
    db.refresh(offer)
    return _offer_out(db, offer)


@router.patch("/offers/{offer_id}", response_model=OfferOut)
def update_branch_offer(offer_id: str, payload: OfferCreate, db: DbSession, user: CurrentUser):
    store_staff(user)
    branch = _branch(user, db)
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise NotFound("Offer not found.", code="offer_missing")
    if offer.branch_id is None or offer.branch_id != branch.id:
        raise Conflict("Only offers created at your branch can be edited here.", code="offer_locked")
    missing = set(payload.product_ids) - _stocked_ids(db, branch.id, payload.product_ids)
    if missing:
        raise NotFound("Every offer item must be stocked at your branch.", code="product_missing")
    data = payload.model_dump()
    data.pop("product_ids")
    data["branch_id"] = branch.id
    for key, value in data.items():
        setattr(offer, key, value)
    db.execute(delete(OfferProduct).where(OfferProduct.offer_id == offer.id))
    for pid in dict.fromkeys(payload.product_ids):
        db.add(OfferProduct(offer_id=offer.id, product_id=pid))
    db.commit()
    db.refresh(offer)
    return _offer_out(db, offer)


# ---------------------------------------------------------------- products
@router.post("/products", status_code=201)
def add_store_product(payload: StoreProductRequest, db: DbSession, user: CurrentUser):
    """Add a product from the store console: catalogue entry + shelf stock."""
    store_staff(user)
    branch = _branch(user, db)
    product = db.scalars(select(Product).where(Product.barcode == payload.barcode)).first()
    if product is not None and product.supermarket_id != branch.store_id:
        raise Conflict(
            "That barcode is already a product of another supermarket.",
            code="barcode_taken",
        )
    if product is None:
        product = Product(
                supermarket_id=branch.store_id,
                barcode=payload.barcode,
                name=payload.name.strip(),
                brand=payload.brand.strip(),
                category=payload.category.strip(),
                hsn_code=payload.hsn_code.strip(),
                gst_percent=payload.gst_percent,
                unit=payload.unit,
                mrp_paise=payload.mrp_paise,
                weight_g=payload.weight_g,
                image_hue=payload.image_hue,
                is_active=True,
            )
        db.add(product)
        db.flush()
    else:
        # known product of this brand: label/price updates are welcome
        product.name = payload.name.strip()
        product.brand = payload.brand.strip() or product.brand
        product.category = payload.category.strip() or product.category
        product.gst_percent = payload.gst_percent
        product.mrp_paise = payload.mrp_paise or product.mrp_paise
        product.weight_g = payload.weight_g or product.weight_g

    price = payload.price_paise if payload.price_paise is not None else product.mrp_paise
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
            low_stock_threshold=payload.low_stock_threshold,
        )
        db.add(bp)
    else:
        bp.price_paise = price
        bp.stock_qty += payload.stock_qty
        bp.low_stock_threshold = payload.low_stock_threshold

    # batch dates are per-branch stock
    if payload.manufactured_date:
        try:
            bp.manufactured_date = datetime.fromisoformat(payload.manufactured_date)
        except ValueError:
            pass
    if payload.expiry_date:
        try:
            bp.expiry_date = datetime.fromisoformat(payload.expiry_date)
        except ValueError:
            pass

    if payload.stock_qty > 0:
        db.add(
            StockMovement(
                branch_id=branch.id,
                product_id=product.id,
                delta=payload.stock_qty,
                balance_after=bp.stock_qty,
                reason=StockReason.RESTOCK,
                actor_id=user.id,
                note="New product listed at the branch",
                created_at=datetime.utcnow(),
            )
        )
    db.commit()
    return {
        "ok": True,
        "product_id": product.id,
        "barcode": product.barcode,
        "name": product.name,
        "stock_qty": bp.stock_qty,
        "price_paise": bp.price_paise,
        "message": f"{product.name} listed at {branch.name}",
    }
