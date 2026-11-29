"""Full API behaviour tests: auth, cart, offers, payments, exit pass, dashboards."""

from __future__ import annotations

import hashlib
import hmac
import uuid

from app.services.payments import expected_signature


def branch_of(client):
    stores = client.get("/api/stores").json()
    return stores[0]["branches"][0]


def codes_at(client, branch_id, limit=5, headers=None):
    found = client.get(
        f"/api/products/search?branch_id={branch_id}&q=&limit={limit}", headers=headers
    ).json()
    return [i["barcode"] for i in found.get("items", [])]


def pay_order(client, headers, codes=None, key=None, branch=None):
    """Create a fresh basket and check out online through the test gateway."""
    branch = branch or branch_of(client)
    client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=headers)
    for code in codes or codes_at(client, branch["id"], 4, headers):
        res = client.post("/api/cart/items", json={"barcode": code, "qty": 1}, headers=headers)
        assert res.status_code == 200, res.text
    res = client.post(
        "/api/checkout",
        json={"payment_mode": "online", "idempotency_key": key or ("k-" + uuid.uuid4().hex[:12])},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()


def confirm(client, headers, payment, good=True):
    pid = "pay_" + uuid.uuid4().hex[:10]
    secret = payment["signature_secret"]
    sig = expected_signature(payment["gateway_order_id"], pid, secret) if good else "0" * 64
    return client.post(
        "/api/checkout/confirm",
        json={
            "gateway_order_id": payment["gateway_order_id"],
            "gateway_payment_id": pid,
            "gateway_signature": sig,
            "method": "upi",
        },
        headers=headers,
    )


# --------------------------------------------------------------------- auth
def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["database"] == "up"


def test_signup_login_refresh_logout(client):
    phone = "9" + str(int(uuid.uuid4().int) % 10**9).zfill(9)
    res = client.post(
        "/api/auth/signup",
        json={"full_name": "New User", "phone": phone, "password": "strongpass1"},
    )
    assert res.status_code == 201, res.text
    tokens = res.json()
    assert tokens["user"]["role"] == "customer"

    auth = {"Authorization": "Bearer " + tokens["access_token"]}
    assert client.get("/api/auth/me", headers=auth).json()["phone"] == phone

    refreshed = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200

    old = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert old.status_code == 401  # refresh tokens rotate

    out = client.post("/api/auth/logout", json={"refresh_token": refreshed.json()["refresh_token"]})
    assert out.status_code == 200


def test_signup_rejects_weak_password(client):
    res = client.post(
        "/api/auth/signup",
        json={"full_name": "Weak", "phone": "9123456712", "password": "abc"},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "validation_error"


def test_duplicate_phone_rejected(client):
    payload = {"full_name": "Dup", "phone": "9000000003", "password": "strongpass1"}
    res = client.post("/api/auth/signup", json=payload)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "phone_taken"


def test_wrong_password_rejected(client):
    res = client.post("/api/auth/login", json={"identifier": "customer@scan2go.test", "password": "nope12345"})
    assert res.status_code == 401


def test_auth_routes_are_rate_limited(client):
    codes = []
    for _ in range(14):
        codes.append(
            client.post(
                "/api/auth/login", json={"identifier": "nobody@nowhere.test", "password": "zzzzzzzz"}
            ).status_code
        )
    assert 429 in codes


# ---------------------------------------------------------------------- cart
def test_branch_selection_and_empty_cart(client, customer, branch_id):
    res = client.post("/api/cart/select-branch", json={"branch_id": branch_id}, headers=customer)
    assert res.status_code == 200
    assert res.json()["item_count"] == 0


def test_add_scan_and_remove(client, customer, cart, sample_barcodes):
    for code in sample_barcodes:
        res = client.post("/api/cart/items", json={"barcode": code, "qty": 1}, headers=customer)
        assert res.status_code == 200
    data = res.json()
    assert data["item_count"] == len(sample_barcodes)
    assert data["total_paise"] > 0

    scan = client.post("/api/cart/scan", json={"barcode": sample_barcodes[0]}, headers=customer)
    assert scan.status_code == 200
    assert scan.json()["name"]

    line = data["lines"][0]
    assert client.put(f"/api/cart/items/{line['product_id']}", json={"qty": 3}, headers=customer).status_code == 200
    removed = client.post("/api/cart/items/remove", json={"product_id": line["product_id"]}, headers=customer)
    assert removed.status_code == 200
    assert all(l["qty"] != 3 for l in removed.json()["lines"])


def test_unknown_barcode(client, customer, cart):
    res = client.post("/api/cart/items", json={"barcode": "0000000000000", "qty": 1}, headers=customer)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "barcode_unknown"


def test_totals_match_server_calculation(client, customer, cart, branch):
    for code in codes_at(client, branch["id"], 4, customer):
        client.post("/api/cart/items", json={"barcode": code, "qty": 2}, headers=customer)
    c = client.get("/api/cart", headers=customer).json()
    assert c["subtotal_paise"] == sum(l["gross_paise"] for l in c["lines"])
    assert c["discount_total_paise"] == sum(l["discount_paise"] for l in c["lines"])
    assert c["gst_total_paise"] == sum(l["gst_paise"] for l in c["lines"])
    assert c["total_paise"] == c["taxable_paise"] + c["gst_total_paise"]
    assert sum(s["cgst_paise"] + s["sgst_paise"] for s in c["gst_breakup"]) == c["gst_total_paise"]


def test_offers_apply_and_recalculate(client, customer, cart, branch, sample_barcodes):
    offers = client.get(f"/api/offers?branch_id={branch['id']}").json()
    eligible = {pid for o in offers for pid in o.get("product_ids", [])}
    stocked = client.get(f"/api/products/search?branch_id={branch['id']}&q=&limit=40", headers=customer).json().get("items", [])
    hits = [i for i in stocked if i["product_id"] in eligible]
    assert hits, "this branch should stock at least one product that has an offer"

    for item in hits[:2]:
        client.post("/api/cart/items", json={"barcode": item["barcode"], "qty": 2}, headers=customer)
    with_offer = client.get("/api/cart", headers=customer).json()
    assert with_offer["discount_total_paise"] > 0
    assert with_offer["applied_offers"], "an offer should apply to the basket"

    client.delete("/api/cart", headers=customer)
    client.post("/api/cart/items", json={"barcode": "0000000000000", "qty": 1}, headers=customer)
    without = client.get("/api/cart", headers=customer).json()
    assert without["item_count"] == 0  # unknown barcode is rejected, basket stays empty


def test_search_requires_customer_role(client, staff):
    assert client.get("/api/products/search?branch_id=x&q=a", headers=staff).status_code == 403


# ------------------------------------------------------------------- payment
def test_online_payment_flow_and_exit_pass(client, customer):
    body = pay_order(client, customer)
    order = body["order"]
    payment = body["payment"]
    assert payment["simulated"] is True
    assert order["status"] == "pending_payment"

    bad = confirm(client, customer, payment, good=False)
    assert bad.status_code == 402
    assert bad.json()["error"]["code"] == "signature_invalid"

    ok = confirm(client, customer, payment)
    assert ok.status_code == 200, ok.text
    paid = ok.json()
    assert paid["status"] == "paid"
    assert paid["bill"]["bill_no"].startswith(branch_of(client)["code"][:2])
    assert paid["exit_token"]["code"]

    again = confirm(client, customer, payment)
    assert again.status_code == 200
    assert again.json()["bill"]["bill_no"] == paid["bill"]["bill_no"]


def test_exit_pass_is_single_use(client, customer, staff, branch):
    body = pay_order(client, customer, branch=branch)
    confirm(client, customer, body["payment"])
    code = client.get("/api/orders/" + body["order"]["order_id"], headers=customer).json()["exit_token"]["code"]

    first = client.post("/api/staff/exit/verify", json={"code": code}, headers=staff)
    assert first.status_code == 200
    assert first.json()["valid"] is True
    assert first.json()["bill_no"]

    second = client.post("/api/staff/exit/verify", json={"code": code}, headers=staff)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "exit_token_used"


def test_tampered_exit_pass_rejected(client, customer, staff, branch):
    body = pay_order(client, customer, branch=branch)
    confirm(client, customer, body["payment"])
    code = client.get("/api/orders/" + body["order"]["order_id"], headers=customer).json()["exit_token"]["code"]
    payload, sig = code.split(".")
    tampered = payload + "." + ("A" * len(sig))
    res = client.post("/api/staff/exit/verify", json={"code": tampered}, headers=staff)
    assert res.status_code == 404


def test_cash_order_needs_staff_confirmation(client, customer, staff, branch):
    client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=customer)
    for code in codes_at(client, branch["id"], 2, customer):
        client.post("/api/cart/items", json={"barcode": code, "qty": 1}, headers=customer)

    res = client.post(
        "/api/checkout", json={"payment_mode": "cash", "idempotency_key": "cash-" + uuid.uuid4().hex[:10]}, headers=customer
    )
    order = res.json()["order"]
    assert order["status"] == "cash_pending"
    assert order["exit_token"] is None

    detail = client.get("/api/orders/" + order["order_id"], headers=customer).json()
    assert detail["status"] == "cash_pending"

    confirmed = client.post("/api/staff/cash/confirm", json={"order_no": order["order_no"]}, headers=staff)
    assert confirmed.status_code == 200
    assert confirmed.json()["exit_code"]

    repeat = client.post("/api/staff/cash/confirm", json={"order_no": order["order_no"]}, headers=staff)
    assert repeat.status_code == 200  # idempotent


def test_checkout_is_idempotent(client, customer):
    branch = branch_of(client)
    client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=customer)
    client.post("/api/cart/items", json={"barcode": codes_at(client, branch["id"], 1, customer)[0], "qty": 1}, headers=customer)
    key = "dup-" + uuid.uuid4().hex[:8]
    first = client.post("/api/checkout", json={"payment_mode": "cash", "idempotency_key": key}, headers=customer)
    assert first.status_code == 200, first.text
    second = client.post("/api/checkout", json={"payment_mode": "cash", "idempotency_key": key}, headers=customer)
    assert second.status_code == 200, second.text
    assert first.json()["order"]["order_no"] == second.json()["order"]["order_no"]
    assert first.json()["order"]["total_paise"] == second.json()["order"]["total_paise"]


def test_empty_cart_cannot_check_out(client, customer):
    branch = branch_of(client)
    client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=customer)
    res = client.post(
        "/api/checkout", json={"payment_mode": "cash", "idempotency_key": "empty-" + uuid.uuid4().hex[:8]}, headers=customer
    )
    assert res.status_code in (404, 409)


def test_stock_drops_only_after_payment(client, customer, staff, branch):
    code = codes_at(client, branch["id"], 1, customer)[0]
    body = pay_order(client, customer, codes=[code], key="stock-" + uuid.uuid4().hex[:8], branch=branch)
    before = _stock(client, staff, code)
    client.get("/api/checkout/status/" + body["order"]["order_id"], headers=customer)
    assert _stock(client, staff, code) == before

    confirm(client, customer, body["payment"])
    assert _stock(client, staff, code) == before - 1


def _stock(client, staff, barcode):
    inv = client.get("/api/staff/inventory", headers=staff).json()
    row = next(i for i in inv["items"] if i["barcode"] == barcode)
    return row["stock_qty"]


def test_restock_adds_stock(client, staff):
    code = client.get("/api/staff/inventory", headers=staff).json()["items"][0]["barcode"]
    before = _stock(client, staff, code)
    res = client.post(
        "/api/staff/inventory/restock",
        json={"barcode": code, "quantity": 7, "note": "unit test"},
        headers=staff,
    )
    assert res.status_code == 200
    assert _stock(client, staff, code) == before + 7


def test_bill_pdf_and_history(client, customer):
    body = pay_order(client, customer)
    confirm(client, customer, body["payment"])
    order_id = body["order"]["order_id"]
    pdf = client.get(f"/api/orders/{order_id}/bill.pdf", headers=customer)
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"
    assert "attachment" in pdf.headers.get("content-disposition", "")

    orders = client.get("/api/orders", headers=customer).json()
    assert orders["total_orders"] >= 1


def test_exit_qr_png(client, customer):
    body = pay_order(client, customer)
    confirm(client, customer, body["payment"])
    res = client.get(f"/api/orders/{body['order']['order_id']}/exit-qr.png", headers=customer)
    assert res.status_code == 200
    assert res.content[:4] == b"\x89PNG"


# ------------------------------------------------------------------- staff
def test_staff_is_scoped_to_branch(client, staff, admin):
    me = client.get("/api/auth/me", headers=staff).json()
    assert me["role"] == "store"
    assert me["branch_name"]
    assert client.get("/api/staff/inventory", headers=admin).status_code == 403


def test_staff_top_sellers_and_sales(client, staff):
    top = client.get("/api/staff/top-sellers", headers=staff)
    assert top.status_code == 200
    sales = client.get("/api/staff/sales", headers=staff)
    assert sales.status_code == 200
    assert sales.json()["orders_count"] >= 1


def test_verify_worker_sweep_is_safe(client, admin):
    res = client.post("/api/admin/verify/sweep", headers=admin)
    assert res.status_code == 200
    assert "checked" in res.json()


# ------------------------------------------------------------------- admin
def test_admin_overview_and_lists(client, admin):
    ov = client.get("/api/admin/overview", headers=admin)
    assert ov.status_code == 200
    assert ov.json()["products_total"] > 20
    assert client.get("/api/admin/users", headers=admin).status_code == 200
    assert len(client.get("/api/admin/offers", headers=admin).json()) >= 5
    assert client.get("/api/admin/reports/sales", headers=admin).status_code == 200


def test_admin_can_deactivate_and_restore(client, admin):
    phone = "7" + str(int(uuid.uuid4().int) % 10**9).zfill(9)
    created = client.post(
        "/api/auth/signup",
        json={"full_name": "Temp User", "phone": phone, "password": "strongpass1"},
    )
    uid = created.json()["user"]["id"]
    off = client.patch(f"/api/admin/users/{uid}", json={"is_active": False}, headers=admin)
    assert off.status_code == 200
    assert off.json()["is_active"] is False

    blocked = client.post("/api/auth/login", json={"identifier": phone, "password": "strongpass1"})
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "account_disabled"

    on = client.patch(f"/api/admin/users/{uid}", json={"is_active": True}, headers=admin)
    assert on.json()["is_active"] is True
    assert client.post("/api/auth/login", json={"identifier": phone, "password": "strongpass1"}).status_code == 200


def test_admin_cannot_deactivate_self(client, admin):
    me = client.get("/api/auth/me", headers=admin).json()
    res = client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False}, headers=admin)
    assert res.status_code == 409


def test_admin_offer_crud(client, admin):
    products = client.get("/api/admin/products?limit=5", headers=admin).json()
    assert products and products[0]["id"]
    created = client.post(
        "/api/admin/offers",
        json={
            "name": "Unit Test Offer",
            "description": "",
            "offer_type": "percent",
            "product_ids": [products[0]["id"]],
            "discount_percent": 5,
            "discount_paise": 0,
            "buy_qty": 0,
            "get_qty": 0,
            "combo_price_paise": 0,
            "priority": 90,
            "is_stackable": False,
            "max_discount_paise": None,
            "is_active": False,
        },
        headers=admin,
    )
    assert created.status_code == 201, created.text
    assert created.json()["product_ids"] == [products[0]["id"]]

    listed = client.get("/api/admin/offers", headers=admin).json()
    assert any(o["name"] == "Unit Test Offer" for o in listed)

    toggled = client.patch(
        f"/api/admin/offers/{created.json()['id']}",
        json=dict(
            name="Unit Test Offer", description="", offer_type="percent",
            product_ids=[products[0]["id"]], branch_id=None, discount_percent=5,
            discount_paise=0, buy_qty=0, get_qty=0, combo_price_paise=0,
            priority=90, is_stackable=False, max_discount_paise=None, is_active=True,
        ),
        headers=admin,
    )
    assert toggled.status_code == 200
    assert toggled.json()["is_active"] is True


def test_admin_offer_rejects_unknown_product(client, admin):
    res = client.post(
        "/api/admin/offers",
        json={
            "name": "Bad", "description": "", "offer_type": "percent",
            "product_ids": ["00000000-0000-0000-0000-000000000000"],
            "discount_percent": 5, "discount_paise": 0, "buy_qty": 0, "get_qty": 0,
            "combo_price_paise": 0, "priority": 90, "is_stackable": False,
            "max_discount_paise": None, "is_active": True,
        },
        headers=admin,
    )
    assert res.status_code == 404


# ------------------------------------------------------------ isolation
def test_role_isolation(client, customer, staff):
    assert client.get("/api/admin/overview", headers=customer).status_code == 403
    assert client.get("/api/admin/users", headers=staff).status_code == 403
    assert client.get("/api/staff/inventory", headers=customer).status_code == 403
    good = {"barcode": "9988776655443", "name": "Role Probe", "mrp_paise": 100, "stock_qty": 1}
    assert client.post("/api/staff/products", json=good, headers=customer).status_code == 403
    assert client.post("/api/admin/products", json=good, headers=staff).status_code == 403
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/auth/login", json={"identifier": "a@b.c", "password": "x"}).status_code in (401, 422)


def test_staff_can_add_product_to_own_store(client, staff, customer, branch):
    """Stock staff list what lands on the shelf - not just the admin."""
    code = "9" + str(int(uuid.uuid4().int) % 10**11).zfill(11)
    payload = {
        "barcode": code, "name": "Shelf New Item", "brand": "LocalBrand",
        "category": "Snacks", "gst_percent": 12, "unit": "pc",
        "mrp_paise": 4500, "stock_qty": 30, "price_paise": 4250,
    }
    res = client.post("/api/staff/products", json=payload, headers=staff)
    assert res.status_code == 201, res.text
    made = res.json()
    assert made["created"] is True
    assert made["stock_qty"] == 30

    # the new barcode is immediately scannable by a customer at that branch
    client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=customer)
    scan = client.post("/api/cart/scan", json={"barcode": code}, headers=customer)
    assert scan.status_code == 200, scan.text
    assert scan.json()["name"] == "Shelf New Item"


def test_staff_add_is_idempotent_and_scoped(client, staff, branch):
    code = "8" + str(int(uuid.uuid4().int) % 10**11).zfill(11)
    first = client.post("/api/staff/products", json={
        "barcode": code, "name": "Repeat Item", "gst_percent": 5,
        "mrp_paise": 1000, "stock_qty": 5,
    }, headers=staff)
    assert first.status_code == 201
    second = client.post("/api/staff/products", json={
        "barcode": code, "name": "Repeat Item", "gst_percent": 5,
        "mrp_paise": 1000, "stock_qty": 3,
    }, headers=staff)
    assert second.status_code == 201
    body = second.json()
    assert body["created"] is False          # not duplicated
    assert body["stock_qty"] == 8            # stock added on top


def test_staff_cannot_take_another_store_barcode(client, staff, admin):
    """A barcode owned by a different supermarket must not be hijacked."""
    other = client.post("/api/admin/stores", json={
        "name": "Rival Mart", "code": "RM", "tagline": "Rivals",
    }, headers=admin)
    assert other.status_code == 201, other.text
    store_id = other.json()["id"]

    made = client.post("/api/admin/products", json={
        "supermarket_id": store_id, "barcode": "7771234567890",
        "name": "Rival Item", "gst_percent": 5, "mrp_paise": 1000,
    }, headers=admin)
    assert made.status_code == 201, made.text

    steal = client.post("/api/staff/products", json={
        "barcode": "7771234567890", "name": "Stolen", "stock_qty": 5,
    }, headers=staff)
    assert steal.status_code == 409
    assert steal.json()["error"]["code"] == "barcode_other_store"


def test_other_customer_cannot_read_bill(client, customer):
    body = pay_order(client, customer)
    confirm(client, customer, body["payment"])
    other = client.post(
        "/api/auth/signup",
        json={"full_name": "Other", "phone": "8" + str(int(uuid.uuid4().int) % 10**9).zfill(9), "password": "strongpass1"},
    ).json()
    auth = {"Authorization": "Bearer " + other["access_token"]}
    res = client.get(f"/api/orders/{body['order']['order_id']}", headers=auth)
    assert res.status_code == 403