from __future__ import annotations

from datetime import datetime

from pymongo.database import Database

from app.core.errors import Conflict, NotFound, OutOfStock
from app.models.cart import Cart, CartItem
from app.models.catalog import Branch, BranchProduct, Product, Store
from app.models.enums import CartStatus
from app.models.user import User
from app.schemas.shop import (
    AppliedOfferOut,
    CartLineOut,
    CartOut,
    GstSlabOut,
)
from app.services.catalog import (
    describe_offer,
    get_branch_product,
    get_product_by_barcode,
    load_offers_for_branch,
    offers_for_products,
)
from app.services.pricing import PriceLine, compute_totals

MAX_QTY_PER_LINE = 99


def active_cart(db: Database, user_id: str, branch_id: str) -> Cart | None:
    return Cart.objects(user_id=user_id, branch_id=branch_id, status=CartStatus.ACTIVE).first()


def get_or_create_cart(db: Database, user: User, branch: Branch) -> Cart:
    cart = active_cart(db, user.id, branch.id)
    if cart is None:
        # carts opened at other branches are abandoned in one atomic update
        Cart.objects(
            user_id=user.id, status=CartStatus.ACTIVE, branch_id__ne=branch.id
        ).update(set__status=CartStatus.ABANDONED)
        cart = Cart(user_id=user.id, branch_id=branch.id, status=CartStatus.ACTIVE)
        cart.save()
    return cart


def ensure_branch(db: Database, branch_id: str) -> Branch:
    branch = Branch.objects(id=branch_id).first()
    if branch is None or not branch.is_active:
        raise NotFound("That branch is not available.", code="branch_unavailable")
    store = Store.objects(id=branch.store_id).first()
    if store is None or not store.is_active:
        raise NotFound("That store is not available.", code="store_unavailable")
    return branch


def _products_by_id(product_ids: list[str]) -> dict[str, Product]:
    if not product_ids:
        return {}
    return {p.id: p for p in Product.objects(id__in=product_ids)}


def cart_lines_for_pricing(db: Database, cart: Cart) -> list[PriceLine]:
    products = _products_by_id([i.product_id for i in cart.items])
    lines: list[PriceLine] = []
    for item in cart.items:
        product = products.get(item.product_id)
        if product is None or not product.is_active:
            continue
        bp = get_branch_product(db, cart.branch_id, product.id)
        if bp is None:
            continue
        lines.append(
            PriceLine(
                product_id=product.id,
                barcode=product.barcode,
                name=product.name,
                unit=product.unit,
                gst_percent=product.gst_percent,
                qty=item.qty,
                unit_price_paise=bp.price_paise,
            )
        )
    return lines


def price_cart(db: Database, cart: Cart):
    lines = cart_lines_for_pricing(db, cart)
    offers = load_offers_for_branch(db, cart.branch_id)
    return compute_totals(lines, offers)


def build_cart_response(db: Database, cart: Cart) -> CartOut:
    totals = price_cart(db, cart)
    branch = Branch.objects(id=cart.branch_id).first()
    store = Store.objects(id=branch.store_id).first() if branch else None

    item_map = {i.product_id: i for i in cart.items}
    products = _products_by_id(list(item_map.keys()))
    lines: list[CartLineOut] = []
    for priced in totals.lines:
        ln = priced.line
        item = item_map.get(ln.product_id)
        bp = get_branch_product(db, cart.branch_id, ln.product_id)
        product: Product | None = products.get(item.product_id) if item else None
        changed = bool(item and bp and item.added_unit_price_paise != bp.price_paise)
        lines.append(
            CartLineOut(
                product_id=ln.product_id,
                barcode=ln.barcode,
                name=ln.name,
                brand=product.brand if product else "",
                unit=ln.unit,
                qty=ln.qty,
                weight_g=product.weight_g if product else 0,
                total_weight_g=(product.weight_g if product else 0) * ln.qty,
                manufactured_date=bp.manufactured_date.date().isoformat() if bp and bp.manufactured_date else None,
                expiry_date=bp.expiry_date.date().isoformat() if bp and bp.expiry_date else None,
                unit_price_paise=ln.unit_price_paise,
                mrp_paise=product.mrp_paise if product else 0,
                gst_percent=ln.gst_percent,
                gross_paise=priced.gross_paise,
                discount_paise=priced.discount_paise,
                taxable_paise=priced.taxable_paise,
                gst_paise=priced.gst_paise,
                total_paise=priced.total_paise,
                offer_tags=priced.offer_tags,
                stock_qty=bp.stock_qty if bp else 0,
                price_changed=changed,
                current_price_paise=bp.price_paise if bp else 0,
                available_qty=max(0, (bp.stock_qty if bp else 0) - (item.qty if item else 0)),
            )
        )

    total_weight_g = sum(l.weight_g * l.qty for l in lines)
    return CartOut(
        cart_id=cart.id,
        branch_id=cart.branch_id,
        branch_name=branch.name if branch else "",
        store_name=store.name if store else "",
        status=cart.status.value,
        lines=lines,
        applied_offers=[
            AppliedOfferOut(
                offer_id=a.offer_id, name=a.name, offer_type=a.offer_type, discount_paise=a.discount_paise
            )
            for a in totals.applications
        ],
        gst_breakup=[
            GstSlabOut(
                gst_percent=s.gst_percent,
                taxable_paise=s.taxable_paise,
                cgst_paise=s.cgst_paise,
                sgst_paise=s.sgst_paise,
                total_paise=s.total_paise,
            )
            for s in totals.gst_breakup
        ],
        item_count=totals.item_count,
        total_qty=totals.total_qty,
        subtotal_paise=totals.subtotal_paise,
        discount_total_paise=totals.discount_total_paise,
        taxable_paise=totals.taxable_paise,
        gst_total_paise=totals.gst_total_paise,
        total_paise=totals.total_paise,
        saved_paise=totals.saved_paise,
        total_weight_g=total_weight_g,
        updated_at=cart.updated_at,
    )


def scan_barcode(db: Database, branch: Branch, barcode: str, cart: Cart | None = None) -> dict:
    code = barcode.strip()
    product = get_product_by_barcode(db, code)
    if product is None:
        raise NotFound(f"Barcode {code} is not in the catalogue.", code="barcode_unknown")

    bp = get_branch_product(db, branch.id, product.id)
    if bp is None:
        raise NotFound(
            f"{product.name} is not stocked at {branch.name}.", code="product_not_in_branch"
        )

    specs = offers_for_products(db, branch.id, [product.id])
    in_cart = 0
    if cart is not None:
        for item in cart.items:
            if item.product_id == product.id:
                in_cart = item.qty

    return {
        "found": True,
        "product_id": product.id,
        "barcode": product.barcode,
        "name": product.name,
        "brand": product.brand,
        "unit": product.unit,
        "category": product.category,
        "hsn_code": product.hsn_code,
        "gst_percent": product.gst_percent,
        "mrp_paise": product.mrp_paise,
        "weight_g": product.weight_g,
        "manufactured_date": bp.manufactured_date.date().isoformat() if bp.manufactured_date else None,
        "expiry_date": bp.expiry_date.date().isoformat() if bp.expiry_date else None,
        "price_paise": bp.price_paise,
        "stock_qty": bp.stock_qty,
        "in_cart_qty": in_cart,
        "offers": [
            {"id": s.id, "name": s.name, "offer_type": s.offer_type.value, "detail": describe_offer(s)}
            for s in specs
            if product.id in s.product_ids
        ],
    }


def add_item(db: Database, cart: Cart, barcode: str, qty: int = 1) -> None:
    product = get_product_by_barcode(db, barcode)
    if product is None:
        raise NotFound(f"Barcode {barcode} is not in the catalogue.", code="barcode_unknown")
    bp = get_branch_product(db, cart.branch_id, product.id)
    if bp is None:
        raise NotFound(f"{product.name} is not stocked here.", code="product_not_in_branch")

    # a barcode that is already in the basket is never added a second time:
    # scanning is a one-shot action, quantity changes use the +/- steppers
    if any(i.product_id == product.id for i in cart.items):
        raise Conflict(
            f"{product.name} is already in your basket.",
            code="already_in_cart",
        )

    item = next((i for i in cart.items if i.product_id == product.id), None)
    new_qty = (item.qty if item else 0) + qty
    if new_qty > MAX_QTY_PER_LINE:
        raise Conflict(f"Maximum {MAX_QTY_PER_LINE} units per item.", code="qty_limit")
    if new_qty > bp.stock_qty:
        raise OutOfStock(
            f"Only {bp.stock_qty} unit(s) of {product.name} left in stock.", code="out_of_stock"
        )

    if item is None:
        cart.items.append(
            CartItem(product_id=product.id, qty=new_qty, added_unit_price_paise=bp.price_paise)
        )
    else:
        item.qty = new_qty
    cart.save()


def set_qty(db: Database, cart: Cart, product_id: str, qty: int) -> None:
    item = next((i for i in cart.items if i.product_id == product_id), None)
    if item is None:
        raise NotFound("That item is not in your cart.", code="cart_item_missing")
    if qty <= 0:
        cart.items.remove(item)
        cart.save()
        return
    if qty > MAX_QTY_PER_LINE:
        raise Conflict(f"Maximum {MAX_QTY_PER_LINE} units per item.", code="qty_limit")
    bp = get_branch_product(db, cart.branch_id, product_id)
    if bp is None:
        raise NotFound("That item is no longer available at this branch.", code="product_not_in_branch")
    if qty > bp.stock_qty:
        raise OutOfStock(f"Only {bp.stock_qty} unit(s) left in stock.", code="out_of_stock")
    bp_now = get_branch_product(db, cart.branch_id, product_id)
    if bp_now:
        item.added_unit_price_paise = bp_now.price_paise
    item.qty = qty
    cart.save()


def remove_item(db: Database, cart: Cart, product_id: str) -> None:
    item = next((i for i in cart.items if i.product_id == product_id), None)
    if item is None:
        raise NotFound("That item is not in your cart.", code="cart_item_missing")
    cart.items.remove(item)
    cart.save()


def clear_cart(db: Database, cart: Cart) -> None:
    for item in list(cart.items):
        cart.items.remove(item)
    cart.save()


def stock_issues(db: Database, cart: Cart) -> list[str]:
    problems: list[str] = []
    totals = price_cart(db, cart)
    for priced in totals.lines:
        bp = get_branch_product(db, cart.branch_id, priced.line.product_id)
        if bp is None:
            problems.append(f"{priced.line.name} is no longer stocked here.")
        elif bp.stock_qty < priced.line.qty:
            problems.append(
                f"Only {bp.stock_qty} of {priced.line.name} left (you have {priced.line.qty})."
            )
    return problems


def sweep_old_carts(db: Database, user_id: str, branch_id: str) -> None:
    cutoff = datetime.utcnow()
    Cart.objects(
        user_id=user_id,
        branch_id=branch_id,
        status=CartStatus.ACTIVE,
        updated_at__lt=cutoff,
    ).update(set__status=CartStatus.ABANDONED)


def find_branch_product(db: Database, branch_id: str, barcode: str) -> BranchProduct | None:
    product = get_product_by_barcode(db, barcode)
    if product is None:
        return None
    return get_branch_product(db, branch_id, product.id)
