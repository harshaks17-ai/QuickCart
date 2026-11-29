from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, OutOfStock, PaymentError
from app.core.security import utcnow
from app.models.cart import Cart
from app.models.catalog import Branch, BranchProduct, Store
from app.models.enums import (
    CartStatus,
    OrderStatus,
    PaymentMode,
    PaymentStatus,
    StockReason,
    UserRole,
)
from app.models.order import Order, OrderItem, Payment
from app.models.user import User
from app.schemas.order import GatewayOrderOut
from app.schemas.shop import GstSlabOut
from app.services import payments as gateway
from app.services.billing import issue_bill
from app.services.cart import price_cart, stock_issues
from app.services.exits import exit_code_for, issue_exit_token

log = logging.getLogger("scan2go.checkout")


def _next_order_no(db: Session, branch: Branch) -> str:
    from app.models.order import BillCounter

    row = db.get(BillCounter, f"ord-{branch.id}")
    if row is None:
        db.add(BillCounter(branch_id=f"ord-{branch.id}", seq=1))
        db.flush()
        seq = 1
    else:
        seq = db.execute(
            update(BillCounter)
            .where(BillCounter.branch_id == f"ord-{branch.id}")
            .values(seq=BillCounter.seq + 1)
            .returning(BillCounter.seq)
        ).scalar_one()
    return f"{branch.code}-O{seq:06d}"


def existing_order_for_cart(db: Session, cart: Cart) -> Order | None:
    return db.scalars(select(Order).where(Order.cart_id == cart.id)).first()


def create_order(db: Session, user: User, branch: Branch, cart: Cart, mode: PaymentMode, key: str) -> Order:
    existing = db.scalars(select(Order).where(Order.checkout_key == key)).first()
    if existing is not None:
        return existing
    existing = existing_order_for_cart(db, cart)
    if existing is not None and existing.status is not OrderStatus.CANCELLED:
        return existing

    totals = price_cart(db, cart)
    if totals.item_count == 0:
        raise Conflict("Your cart is empty.", code="cart_empty")

    problems = stock_issues(db, cart)
    if problems:
        raise OutOfStock(problems[0], code="stock_unavailable")

    order = Order(
        order_no=_next_order_no(db, branch),
        user_id=user.id,
        branch_id=branch.id,
        cart_id=cart.id,
        status=OrderStatus.PENDING_PAYMENT if mode is PaymentMode.ONLINE else OrderStatus.CASH_PENDING,
        payment_mode=mode,
        item_count=totals.item_count,
        total_qty=totals.total_qty,
        subtotal_paise=totals.subtotal_paise,
        discount_total_paise=totals.discount_total_paise,
        taxable_paise=totals.taxable_paise,
        gst_total_paise=totals.gst_total_paise,
        total_paise=totals.total_paise,
        saved_paise=totals.saved_paise,
        offers_summary=[
            {"offer_id": a.offer_id, "name": a.name, "offer_type": a.offer_type, "discount_paise": a.discount_paise}
            for a in totals.applications
        ],
        applied_offer_ids=totals.applied_offer_ids,
        gst_breakup=[
            {
                "gst_percent": s.gst_percent,
                "taxable_paise": s.taxable_paise,
                "cgst_paise": s.cgst_paise,
                "sgst_paise": s.sgst_paise,
                "total_paise": s.total_paise,
            }
            for s in totals.gst_breakup
        ],
        placed_at=utcnow(),
        checkout_key=key,
    )
    db.add(order)
    db.flush()

    for priced in totals.lines:
        ln = priced.line
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=ln.product_id,
                name=ln.name,
                barcode=ln.barcode,
                brand="",
                hsn_code="",
                gst_percent=ln.gst_percent,
                unit=ln.unit,
                qty=ln.qty,
                unit_price_paise=ln.unit_price_paise,
                gross_paise=priced.gross_paise,
                discount_paise=priced.discount_paise,
                taxable_paise=priced.taxable_paise,
                gst_paise=priced.gst_paise,
                total_paise=priced.total_paise,
                offer_tags=priced.offer_tags,
            )
        )

    cart.status = CartStatus.CONVERTED
    db.flush()
    return order


def snapshot_order_names(db: Session, order: Order) -> None:
    """Copy brand and HSN onto the line from the catalogue.

    Lines whose product has since been removed keep whatever was snapshotted at
    sale time, so historic bills stay intact once the catalogue is cleared.
    """
    from app.models.catalog import Product

    ids = [i.product_id for i in order.items if i.product_id]
    if not ids:
        return
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids))).all()}
    for item in order.items:
        p = products.get(item.product_id) if item.product_id else None
        if p is not None:
            item.brand = p.brand
            item.hsn_code = p.hsn_code
    db.flush()


def start_online_payment(db: Session, order: Order, branch: Branch) -> GatewayOrderOut:
    payment = db.scalars(
        select(Payment).where(Payment.order_id == order.id).order_by(Payment.created_at.desc())
    ).first()
    if payment is not None:
        return GatewayOrderOut(
            order_id=order.id,
            order_no=order.order_no,
            gateway=payment.gateway,
            gateway_order_id=payment.gateway_order_id,
            amount_paise=payment.amount_paise,
            currency=payment.currency,
            key_id=payment.gateway_payload.get("key_id"),
            simulated=payment.gateway == "simulated",
            mode="online",
        )

    g = gateway.create_gateway_order(
        receipt=order.order_no[:40],
        amount_paise=order.total_paise,
        notes={"order_no": order.order_no, "branch": branch.code},
    )
    payment = Payment(
        order_id=order.id,
        gateway=g.gateway,
        gateway_order_id=g.gateway_order_id,
        amount_paise=g.amount_paise,
        currency=g.currency,
        status=PaymentStatus.CREATED,
        gateway_payload={
            "key_id": g.key_id,
            "simulated": g.simulated,
            "signature_secret": g.signature_secret,
            "created_at": datetime.utcnow().isoformat(),
        },
    )
    db.add(payment)
    db.flush()
    db.refresh(order)
    return GatewayOrderOut(
        order_id=order.id,
        order_no=order.order_no,
        gateway=g.gateway,
        gateway_order_id=g.gateway_order_id,
        amount_paise=g.amount_paise,
        currency=g.currency,
        key_id=g.key_id,
        simulated=g.simulated,
        mode="online",
    )


def payment_secret(order: Order, payment: Payment) -> str:
    if payment.gateway == "simulated":
        return payment.gateway_payload.get("signature_secret") or gateway.simulated_secret(order.order_no)
    from app.core.config import settings

    return settings.razorpay_key_secret


def decrement_stock(db: Session, order: Order, actor_id: str | None) -> None:
    from app.models.catalog import StockMovement

    for item in order.items:
        result = db.execute(
            update(BranchProduct)
            .where(
                BranchProduct.branch_id == order.branch_id,
                BranchProduct.product_id == item.product_id,
                BranchProduct.stock_qty >= item.qty,
            )
            .values(stock_qty=BranchProduct.stock_qty - item.qty)
        )
        if result.rowcount != 1:
            raise OutOfStock(
                f"{item.name} just went out of stock. Payment not completed.", code="stock_gone"
            )
        remaining = db.execute(
            select(BranchProduct.stock_qty).where(
                BranchProduct.branch_id == order.branch_id,
                BranchProduct.product_id == item.product_id,
            )
        ).scalar_one()
        db.add(
            StockMovement(
                branch_id=order.branch_id,
                product_id=item.product_id,
                delta=-item.qty,
                balance_after=int(remaining or 0),
                reason=StockReason.SALE,
                ref_order_id=order.id,
                actor_id=actor_id,
                note=f"Order {order.order_no}",
            )
        )
    db.flush()


def confirm_payment(
    db: Session,
    order: Order,
    payment: Payment,
    *,
    gateway_payment_id: str,
    signature: str,
    method: str | None = None,
    verified_by: str = "customer",
) -> Order:
    if order.status in (OrderStatus.PAID, OrderStatus.COMPLETED):
        _sync_payment(payment, gateway_payment_id, method, PaymentStatus.VERIFIED)
        db.flush()
        return order
    if order.status is OrderStatus.CANCELLED:
        raise Conflict("This order was cancelled.", code="order_cancelled")

    secret = payment_secret(order, payment)
    if not gateway.verify_signature(payment.gateway_order_id, gateway_payment_id, signature, secret):
        payment.status = PaymentStatus.FAILED
        payment.last_error = "Signature mismatch"
        payment.attempts += 1
        db.flush()
        raise PaymentError("Payment signature verification failed.", code="signature_invalid")

    if gateway_payment_id and payment.gateway_payment_id not in (None, gateway_payment_id):
        raise PaymentError("This order was already paid with a different reference.", code="payment_conflict")

    if payment.gateway != "simulated":
        remote = gateway.fetch_payment(payment.gateway_order_id)
        if not gateway.payment_is_captured(remote):
            payment.status = PaymentStatus.ATTEMPTED
            payment.attempts += 1
            payment.last_error = "Gateway has not captured this payment yet"
            db.flush()
            raise PaymentError("Payment not captured yet. It will be confirmed automatically.", code="payment_pending")

    decrement_stock(db, order, order.user_id)

    _sync_payment(payment, gateway_payment_id, method, PaymentStatus.VERIFIED)
    payment.verified_at = utcnow()
    payment.last_error = None
    order.status = OrderStatus.PAID
    order.paid_at = utcnow()
    db.flush()

    branch = db.get(Branch, order.branch_id)
    snapshot_order_names(db, order)
    if branch is not None:
        issue_bill(db, order, branch)
    issue_exit_token(db, order)
    db.flush()
    log.info("order %s paid via %s (verified by %s)", order.order_no, payment.gateway, verified_by)
    return order


def _sync_payment(
    payment: Payment, gateway_payment_id: str | None, method: str | None, status: PaymentStatus
) -> None:
    if gateway_payment_id:
        payment.gateway_payment_id = gateway_payment_id
    if method:
        payment.method = method[:32]
    payment.status = status
    db_status = status
    payment.gateway_payload = {**(payment.gateway_payload or {}), "last_status": db_status.value}


def mark_cash_paid(db: Session, order: Order, staff: User, note: str | None = None) -> Order:
    if order.payment_mode is not PaymentMode.CASH:
        raise Conflict("This is an online order.", code="not_cash_order")
    if order.status is OrderStatus.PAID:
        return order
    if order.status is OrderStatus.CANCELLED:
        raise Conflict("This order was cancelled.", code="order_cancelled")

    decrement_stock(db, order, staff.id)
    order.status = OrderStatus.PAID
    order.paid_at = utcnow()
    db.flush()

    branch = db.get(Branch, order.branch_id)
    snapshot_order_names(db, order)
    if branch is not None:
        issue_bill(db, order, branch)
    issue_exit_token(db, order)
    db.flush()
    log.info("cash order %s confirmed by %s (%s)", order.order_no, staff.id, note or "-")
    return order


def pending_payment_for(db: Session, gateway_order_id: str) -> tuple[Order, Payment] | None:
    payment = db.scalars(
        select(Payment).where(Payment.gateway_order_id == gateway_order_id)
    ).first()
    if payment is None:
        return None
    order = db.get(Order, payment.order_id)
    if order is None:
        return None
    return order, payment


def customer_orders(db: Session, user_id: str, limit: int = 30, offset: int = 0) -> list[Order]:
    return list(
        db.scalars(
            select(Order)
            .where(Order.user_id == user_id)
            .order_by(Order.placed_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )


def branch_orders(
    db: Session, branch_id: str, status: str | None = None, limit: int = 50, offset: int = 0
) -> list[Order]:
    stmt = select(Order).where(Order.branch_id == branch_id)
    if status:
        stmt = stmt.where(Order.status == OrderStatus(status))
    return list(db.scalars(stmt.order_by(Order.placed_at.desc()).limit(limit).offset(offset)).all())


def order_by_no(db: Session, order_no: str, branch_id: str | None = None) -> Order:
    order = db.scalars(select(Order).where(Order.order_no == order_no)).first()
    if order is None:
        raise NotFound("Order not found.", code="order_missing")
    if branch_id is not None and order.branch_id != branch_id:
        raise NotFound("Order not found in this branch.", code="order_missing")
    return order


def branch_and_store(db: Session, branch_id: str) -> tuple[Branch, Store]:
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise NotFound("Branch not found.", code="branch_missing")
    store = db.get(Store, branch.store_id)
    if store is None:
        raise NotFound("Store not found.", code="store_missing")
    return branch, store


def build_gst_breakup(order: Order) -> list[GstSlabOut]:
    return [GstSlabOut(**row) for row in (order.gst_breakup or [])]


def staff_user_guard(user: User) -> str:
    if user.role not in (UserRole.STORE, UserRole.ADMIN):
        raise Conflict("Not a staff account.", code="role_forbidden")
    return user.id