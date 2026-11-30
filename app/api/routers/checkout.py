from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import Response

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession
from app.core.errors import Conflict, Forbidden, NotFound
from app.models.cart import Cart
from app.models.catalog import Branch, Store
from app.models.enums import CartStatus, OrderStatus, PaymentMode, PaymentStatus, UserRole
from app.models.order import Order
from app.models.user import User
from app.schemas.order import (
    BillOut,
    CheckoutRequest,
    ExitTokenOut,
    GatewayOrderOut,
    OrderDetailOut,
    OrderItemOut,
    OrderOut,
    OrderSummaryOut,
    PaymentConfirmRequest,
    PaymentStatusOut,
)
from app.schemas.shop import AppliedOfferOut, GstSlabOut
from app.services import cart as cart_service
from app.services import checkout as checkout_service
from app.services.billing import build_bill_pdf, read_pdf, store_pdf
from app.services.exits import exit_code_for, issue_exit_token, short_code
from app.services.payments import expected_signature

router = APIRouter(prefix="/api", tags=["checkout"])


def _customer(user) -> None:
    if user.role is not UserRole.CUSTOMER:
        raise Forbidden("Customer app is for customer accounts.", code="role_forbidden")


def _order_response(db, order: Order, include_code: bool = True) -> OrderOut:
    branch = Branch.objects(id=order.branch_id).first()
    store = Store.objects(id=branch.store_id).first() if branch else None
    bill = order.bill
    payment = order.payments[0] if order.payments else None
    code = exit_code_for(db, order) if include_code else None
    token = order.exit_token
    return OrderOut(
        order_id=order.id,
        order_no=order.order_no,
        status=order.status.value,
        payment_mode=order.payment_mode.value,
        branch_id=order.branch_id,
        branch_name=branch.name if branch else "",
        store_name=store.name if store else "",
        item_count=order.item_count,
        total_qty=order.total_qty,
        subtotal_paise=order.subtotal_paise,
        discount_total_paise=order.discount_total_paise,
        taxable_paise=order.taxable_paise,
        gst_total_paise=order.gst_total_paise,
        total_paise=order.total_paise,
        saved_paise=order.saved_paise,
        placed_at=order.placed_at,
        paid_at=order.paid_at,
        completed_at=order.completed_at,
        bill=BillOut(
            bill_no=bill.bill_no,
            issued_at=bill.issued_at,
            gstin=bill.gstin,
            pdf_url=f"/api/orders/{order.id}/bill.pdf",
        )
        if bill
        else None,
        exit_token=ExitTokenOut(
            code=code,
            expires_at=token.expires_at,
            ttl_seconds=settings.exit_token_ttl_seconds,
            status=token.status.value,
        )
        if code and token
        else None,
        payment_status=payment.status.value if payment else None,
    )


@router.post("/checkout", response_model=dict)
def checkout(payload: CheckoutRequest, user: CurrentUser, db: DbSession):
    _customer(user)
    mode = PaymentMode(payload.payment_mode)

    replay = Order.objects(
        checkout_key=payload.idempotency_key, user_id=user.id
    ).first()
    if replay is not None:
        response: dict = {"order": _order_response(db, replay).model_dump(mode="json"), "replayed": True}
        if replay.payment_mode is PaymentMode.ONLINE:
            branch = cart_service.ensure_branch(db, replay.branch_id)
            gateway_out = checkout_service.start_online_payment(db, replay, branch)
            response["payment"] = gateway_out.model_dump(mode="json")
            if replay.payments:
                response["payment"]["signature_secret"] = checkout_service.payment_secret(
                    replay, replay.payments[0]
                )
        return response

    cart = (
        Cart.objects(user_id=user.id, status=CartStatus.ACTIVE)
        .order_by("-updated_at")
        .first()
    )
    if cart is None:
        raise NotFound("Pick your branch and add items first.", code="cart_missing")
    branch = cart_service.ensure_branch(db, cart.branch_id)

    order = checkout_service.create_order(db, user, branch, cart, mode, payload.idempotency_key)
    checkout_service.snapshot_order_names(db, order)

    response = {"order": _order_response(db, order).model_dump(mode="json")}
    if mode is PaymentMode.ONLINE:
        gateway_out = checkout_service.start_online_payment(db, order, branch)
        response["payment"] = gateway_out.model_dump(mode="json")
        if gateway_out.simulated and order.payments:
            secret = checkout_service.payment_secret(order, order.payments[0])
            response["payment"]["signature_secret"] = secret
            response["payment"]["signature_hint"] = expected_signature(
                gateway_out.gateway_order_id, "<payment_id>", secret
            )
    return response


@router.post("/checkout/confirm", response_model=OrderOut)
def confirm_payment(payload: PaymentConfirmRequest, user: CurrentUser, db: DbSession):
    _customer(user)
    found = checkout_service.pending_payment_for(db, payload.gateway_order_id)
    if found is None:
        raise NotFound("Payment session not found.", code="payment_missing")
    order, payment = found
    if order.user_id != user.id:
        raise Forbidden("This order belongs to another account.", code="order_forbidden")

    checkout_service.confirm_payment(
        db,
        order,
        payment,
        gateway_payment_id=payload.gateway_payment_id,
        signature=payload.gateway_signature,
        method=payload.method,
    )
    return _order_response(db, order)


@router.get("/checkout/status/{order_id}", response_model=PaymentStatusOut)
def payment_status(order_id: str, user: CurrentUser, db: DbSession):
    order = Order.objects(id=order_id).first()
    if order is None or (order.user_id != user.id and user.role is not UserRole.ADMIN):
        raise NotFound("Order not found.", code="order_missing")
    payment = order.payments[0] if order.payments else None
    code = exit_code_for(db, order)
    return PaymentStatusOut(
        order_id=order.id,
        order_no=order.order_no,
        status=order.status.value,
        payment_status=payment.status.value if payment else "none",
        attempts=payment.attempts if payment else 0,
        verified=bool(payment and payment.status is PaymentStatus.VERIFIED),
        bill_no=order.bill.bill_no if order.bill else None,
        exit_code=code,
        message=_status_message(order, payment),
    )


def _status_message(order: Order, payment) -> str:
    if order.status in (OrderStatus.PAID, OrderStatus.COMPLETED):
        return "Payment confirmed. Show the exit pass at the gate."
    if order.status is OrderStatus.CASH_PENDING:
        return "Pay at the cash counter, then ask staff to confirm."
    if payment and payment.status is PaymentStatus.FAILED:
        return payment.last_error or "Payment failed."
    if payment and payment.attempts:
        return "Waiting for gateway confirmation. This updates automatically."
    return "Payment not completed yet."


@router.get("/orders", response_model=OrderSummaryOut)
def my_orders(user: CurrentUser, db: DbSession, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
    _customer(user)
    orders = checkout_service.customer_orders(db, user.id, limit, offset)
    return OrderSummaryOut(
        orders=[_order_response(db, o, include_code=False) for o in orders], total_orders=len(orders)
    )


@router.get("/orders/{order_id}", response_model=OrderDetailOut)
def order_detail(order_id: str, user: CurrentUser, db: DbSession):
    order = Order.objects(id=order_id).first()
    if order is None:
        raise NotFound("Order not found.", code="order_missing")
    if order.user_id != user.id and user.role is not UserRole.ADMIN:
        raise Forbidden("This order belongs to another account.", code="order_forbidden")
    base = _order_response(db, order)
    customer = User.objects(id=order.user_id).first()
    return OrderDetailOut(
        **base.model_dump(),
        items=[
            OrderItemOut(
                product_id=i.product_id,
                name=i.name,
                barcode=i.barcode,
                brand=i.brand,
                hsn_code=i.hsn_code,
                unit=i.unit,
                qty=i.qty,
                unit_price_paise=i.unit_price_paise,
                gross_paise=i.gross_paise,
                discount_paise=i.discount_paise,
                taxable_paise=i.taxable_paise,
                gst_paise=i.gst_paise,
                total_paise=i.total_paise,
                offer_tags=i.offer_tags,
            )
            for i in order.items
        ],
        applied_offers=[AppliedOfferOut(**a) for a in (order.offers_summary or [])],
        gst_breakup=[GstSlabOut(**g) for g in (order.gst_breakup or [])],
        customer_name=customer.full_name if customer else "Guest",
        customer_phone=customer.phone if customer else None,
    )


@router.get("/orders/{order_id}/bill.pdf")
def bill_pdf(order_id: str, user: CurrentUser, db: DbSession):
    order = Order.objects(id=order_id).first()
    if order is None:
        raise NotFound("Order not found.", code="order_missing")
    if order.user_id != user.id and user.role not in (UserRole.ADMIN, UserRole.STORE):
        raise Forbidden("This bill belongs to another account.", code="order_forbidden")
    if order.status not in (OrderStatus.PAID, OrderStatus.COMPLETED, OrderStatus.CASH_PENDING):
        raise Conflict("Bill is generated after payment.", code="bill_not_ready")
    bill = order.bill
    if bill is None:
        raise NotFound("Bill not generated yet.", code="bill_missing")

    # always regenerate so the bill carries the supermarket's current logo
    # and layout (cached PDFs from before did not)
    branch, store = checkout_service.branch_and_store(db, order.branch_id)
    customer = User.objects(id=order.user_id).first()
    data = build_bill_pdf(db, order, bill, branch, store, customer)
    store_pdf(bill, data)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{bill.bill_no}.pdf"'},
    )


@router.get("/orders/{order_id}/exit-qr.png")
def exit_qr_png(order_id: str, user: CurrentUser, db: DbSession):
    import io

    import qrcode

    order = Order.objects(id=order_id).first()
    if order is None or order.user_id != user.id:
        raise NotFound("Order not found.", code="order_missing")
    token = order.exit_token
    if token is None or token.status.value not in ("active", "used"):
        raise Conflict("Exit pass is not ready.", code="exit_not_ready")

    payload = short_code(token)
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0B0416", back_color="#EDE9FE")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return Response(content=buffer.getvalue(), media_type="image/png")


@router.post("/orders/{order_id}/exit-pass", response_model=ExitTokenOut)
def refresh_exit_pass(order_id: str, user: CurrentUser, db: DbSession):
    order = Order.objects(id=order_id).first()
    if order is None or order.user_id != user.id:
        raise NotFound("Order not found.", code="order_missing")
    if order.status not in (OrderStatus.PAID, OrderStatus.COMPLETED):
        raise Conflict("Exit pass unlocks after payment.", code="exit_not_ready")
    try:
        _token, code = issue_exit_token(db, order)
    except Conflict as exc:
        # the pass was already scanned at the gate: say so plainly instead of
        # handing the customer an error they cannot act on
        if exc.code == "exit_token_used":
            raise Conflict(
                "This exit pass was already used at the gate.",
                code="exit_token_used",
            ) from exc
        raise
    token = order.exit_token
    return ExitTokenOut(
        code=code,
        expires_at=token.expires_at,
        ttl_seconds=settings.exit_token_ttl_seconds,
        status=token.status.value,
    )
