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


def test_exit_pass_is_single_use(client, customer, gate, branch):
    body = pay_order(client, customer, branch=branch)
    confirm(client, customer, body["payment"])
    code = client.get("/api/orders/" + body["order"]["order_id"], headers=customer).json()["exit_token"]["code"]

    first = client.post("/api/staff/exit/verify", json={"code": code}, headers=gate)
    assert first.status_code == 200
    assert first.json()["valid"] is True
    assert first.json()["bill_no"]
    # the gate desk sees the itemised basket, not just a green tick
    assert first.json()["items"]
    assert first.json()["item_count"] == len(first.json()["items"])

    second = client.post("/api/staff/exit/verify", json={"code": code}, headers=gate)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "exit_token_used"
    # a refused scan still carries the basket, so the desk can see what the
    # customer is carrying
    assert second.json()["error"]["details"]["items"]
    assert second.json()["error"]["details"]["order_no"]


def test_tampered_exit_pass_rejected(client, customer, gate, branch):
    body = pay_order(client, customer, branch=branch)
    confirm(client, customer, body["payment"])
    code = client.get("/api/orders/" + body["order"]["order_id"], headers=customer).json()["exit_token"]["code"]
    payload, sig = code.split(".")
    tampered = payload + "." + ("A" * len(sig))
    res = client.post("/api/staff/exit/verify", json={"code": tampered}, headers=gate)
    assert res.status_code == 404


def test_cash_order_needs_staff_confirmation(client, customer, cashier, branch):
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

    confirmed = client.post("/api/staff/cash/confirm", json={"order_no": order["order_no"]}, headers=cashier)
    assert confirmed.status_code == 200
    assert confirmed.json()["exit_code"]

    repeat = client.post("/api/staff/cash/confirm", json={"order_no": order["order_no"]}, headers=cashier)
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
def test_admin_overview_and_lists(client, admin, staff):
    ov = client.get("/api/admin/overview", headers=admin)
    assert ov.status_code == 200
    assert ov.json()["products_total"] > 20
    assert client.get("/api/admin/users", headers=admin).status_code == 200
    # offers moved to the store console: the branch owns its own campaigns,
    # the admin watches the network
    assert client.get("/api/staff/offers", headers=admin).status_code == 403
    listed = client.get("/api/staff/offers", headers=staff)
    assert listed.status_code == 200
    assert len(listed.json()) >= 4  # the demo world seeds a campaign plan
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


def _offer_payload(o, **over):
    body = {
        "name": o["name"], "description": o["description"], "offer_type": o["offer_type"],
        "product_ids": o["product_ids"], "branch_id": o["branch_id"],
        "discount_percent": o["discount_percent"], "discount_paise": o["discount_paise"],
        "buy_qty": o["buy_qty"], "get_qty": o["get_qty"], "combo_price_paise": o["combo_price_paise"],
        "priority": o["priority"], "is_stackable": o["is_stackable"],
        "max_discount_paise": o["max_discount_paise"], "is_active": o["is_active"],
    }
    body.update(over)
    return body


def test_store_offer_crud(client, staff):
    me = client.get("/api/auth/me", headers=staff).json()
    stocked = client.get("/api/staff/inventory", headers=staff).json()["items"]
    assert stocked, "the demo branch must have stock before it can run an offer"
    product_ids = [stocked[0]["product_id"]]
    created = client.post(
        "/api/staff/offers",
        json={
            "name": "Store Test Offer", "description": "", "offer_type": "percent",
            "product_ids": product_ids, "discount_percent": 5, "discount_paise": 0,
            "buy_qty": 0, "get_qty": 0, "combo_price_paise": 0, "priority": 90,
            "is_stackable": False, "max_discount_paise": None, "is_active": False,
        },
        headers=staff,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["product_ids"] == product_ids
    assert body["branch_id"] == me["branch_id"]  # always locked to own branch

    listed = client.get("/api/staff/offers", headers=staff).json()
    assert any(o["name"] == "Store Test Offer" for o in listed)

    toggled = client.patch(
        f"/api/staff/offers/{body['id']}",
        json=_offer_payload(body, is_active=True),
        headers=staff,
    )
    assert toggled.status_code == 200
    assert toggled.json()["is_active"] is True

    # demo-seeded offers are global (branch_id NULL): readable here, never
    # editable from a branch console
    globals_ = [o for o in listed if o["branch_id"] is None]
    if globals_:
        locked = client.patch(
            f"/api/staff/offers/{globals_[0]['id']}",
            json=_offer_payload(globals_[0], is_active=True),
            headers=staff,
        )
        assert locked.status_code == 409


def test_store_offer_rejects_unstocked_product(client, staff):
    res = client.post(
        "/api/staff/offers",
        json={
            "name": "Bad", "description": "", "offer_type": "percent",
            "product_ids": ["00000000-0000-0000-0000-000000000000"],
            "discount_percent": 5, "discount_paise": 0, "buy_qty": 0, "get_qty": 0,
            "combo_price_paise": 0, "priority": 90, "is_stackable": False,
            "max_discount_paise": None, "is_active": True,
        },
        headers=staff,
    )
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "product_missing"


# ------------------------------------------------------------ isolation
def test_role_isolation(client, customer, staff):
    assert client.get("/api/admin/overview", headers=customer).status_code == 403
    assert client.get("/api/admin/users", headers=staff).status_code == 403
    assert client.get("/api/staff/inventory", headers=customer).status_code == 403
    assert client.post(
        "/api/staff/offers",
        json={"name": "Nope", "offer_type": "percent", "product_ids": ["x"]},
        headers=customer,
    ).status_code == 403
    assert client.post(
        "/api/staff/products",
        json={"barcode": "8900000000001", "name": "Nope"},
        headers=customer,
    ).status_code == 403
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/auth/login", json={"identifier": "a@b.c", "password": "x"}).status_code in (401, 422)


def test_gate_and_cashier_desks_are_separate(client, staff, gate, cashier):
    """The exit gate and the cash counter are separate logins.

    A store account must not be able to approve an exit or close a cash
    order, and neither desk may reach the other's endpoints.
    """
    fake = "S2GO1:0123456789abcdef0123456789abcdef"
    fake_order = "DM-AHM-01-O999999"

    # the store console cannot verify exits
    assert client.post("/api/staff/exit/verify", json={"code": fake}, headers=staff).status_code == 403
    # nor close a cash order
    assert client.post("/api/staff/cash/confirm", json={"order_no": fake_order}, headers=staff).status_code == 403
    assert client.get("/api/staff/pending-cash", headers=staff).status_code == 403
    # nor read the gate's scan history
    assert client.get("/api/staff/exit/history", headers=staff).status_code == 403

    # the cashier cannot approve an exit
    assert client.post("/api/staff/exit/verify", json={"code": fake}, headers=cashier).status_code == 403
    # the gate cannot close a cash order
    assert client.post("/api/staff/cash/confirm", json={"order_no": fake_order}, headers=gate).status_code == 403
    assert client.get("/api/staff/pending-cash", headers=cashier).status_code == 200
    assert client.get("/api/staff/exit/history", headers=gate).status_code == 200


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


# ------------------------------------------------------- supermarkets & logos
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_logo_upload_validates_magic_bytes(client, admin):
    # a text file wearing a .png name is refused: the bytes decide
    bad = client.post(
        "/api/admin/uploads/logo",
        files={"file": ("logo.png", b"MZ not an image at all", "image/png")},
        headers=admin,
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"

    ok = client.post(
        "/api/admin/uploads/logo",
        files={"file": ("logo.png", PNG_BYTES, "image/png")},
        headers=admin,
    )
    assert ok.status_code == 200, ok.text
    url = ok.json()["url"]
    assert url.startswith("/logos/") and url.endswith(".png")

    # the logo is public: the customer app loads it without a token
    assert client.get(url).status_code == 200


def test_supermarket_creator_flow(client, admin):
    logo = client.post(
        "/api/admin/uploads/logo",
        files={"file": ("fm.png", PNG_BYTES, "image/png")},
        headers=admin,
    ).json()["url"]

    payload = {
        "name": "FreshMart", "code": "FM", "logo_text": "FM",
        "tagline": "Everyday low price", "accent": "#FF5A1F", "ink": "#14181F",
        "emblem": "basket", "logo_url": logo,
        "login": {
            "full_name": "Meera Rao", "phone": "9110000001",
            "email": "fresh@scan2go.test", "password": "strongpass1",
        },
        "branches": [
            {"name": "FreshMart Gandhinagar", "code": "FM-AHM-01", "city": "Ahmedabad",
             "address": "Sarkhej Road", "gstin": "24AAECS1234F1Z5"},
            {"name": "FreshMart Satellite", "code": "FM-AHM-02", "city": "Ahmedabad",
             "address": "Jodhpur Cross", "gstin": "24AAECS1234F1Z6"},
        ],
    }
    made = client.post("/api/admin/supermarkets", json=payload, headers=admin)
    assert made.status_code == 201, made.text
    out = made.json()
    assert out["store"]["logo_url"] == logo
    assert out["branch_count"] == 2
    assert out["logins"][0]["phone"] == "9110000001"

    # the dashboard login signs straight into the store console
    login = client.post("/api/auth/login", json={"identifier": "9110000001", "password": "strongpass1"})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "store"

    # the second branch went live without a login: the admin hands it one later
    stores = client.get("/api/admin/stores", headers=admin).json()
    fm = next(s for s in stores if s["code"] == "FM")
    b2 = next(b for b in fm["branches"] if b["code"] == "FM-AHM-02")
    extra = client.post(
        "/api/admin/staff",
        json={"branch_id": b2["id"], "full_name": "Karan Rao", "phone": "9110000002", "password": "strongpass1"},
        headers=admin,
    )
    assert extra.status_code == 201, extra.text
    staff2 = client.post("/api/auth/login", json={"identifier": "9110000002", "password": "strongpass1"})
    assert staff2.status_code == 200
    me2 = client.get("/api/auth/me", headers={"Authorization": "Bearer " + staff2.json()["access_token"]}).json()
    assert me2["branch_name"] == "FreshMart Satellite"
    assert me2["branch_id"] != login.json()["user"]["branch_id"]

    # the branch starts empty: no shelf, no offers
    empty_stock = client.get("/api/staff/inventory", headers={"Authorization": "Bearer " + staff2.json()["access_token"]})
    assert empty_stock.status_code == 200
    assert empty_stock.json()["total_skus"] == 0

    # short codes are unique: a second FreshMart is refused
    dup = dict(payload)
    dup["login"] = dict(payload["login"], phone="9110000003")
    dupe = client.post("/api/admin/supermarkets", json=dup, headers=admin)
    assert dupe.status_code == 409
    assert dupe.json()["error"]["code"] == "code_taken"

    # no branch may reuse a code either
    clash = dict(payload)
    clash["code"] = "FR"
    clash["login"] = dict(payload["login"], phone="9110000004")
    clashing = client.post("/api/admin/supermarkets", json=clash, headers=admin)
    assert clashing.status_code == 409

    # non-admins cannot create supermarkets
    staff_headers = client.post("/api/auth/login", json={"identifier": "store@scan2go.test", "password": "scan2go123"})
    assert client.post(
        "/api/admin/supermarkets", json=payload,
        headers={"Authorization": "Bearer " + staff_headers.json()["access_token"]},
    ).status_code == 403


def test_store_adds_product_and_runs_offer(client, staff, customer):
    me = client.get("/api/auth/me", headers=staff).json()
    listing = client.post(
        "/api/staff/products",
        json={
            "barcode": "8900000000199", "name": "Tata Salt 1 kg", "brand": "Tata",
            "category": "Staples", "gst_percent": 5, "unit": "kg", "mrp_paise": 2700,
            "price_paise": 2600, "stock_qty": 40, "low_stock_threshold": 6,
        },
        headers=staff,
    )
    assert listing.status_code == 201, listing.text
    assert listing.json()["barcode"] == "8900000000199"

    inv = client.get("/api/staff/inventory", headers=staff).json()
    row = next(i for i in inv["items"] if i["barcode"] == "8900000000199")
    assert row["price_paise"] == 2600

    # listing the same brand barcode again just restocks the shelf
    again = client.post(
        "/api/staff/products",
        json={
            "barcode": "8900000000199", "name": "Tata Salt 1 kg", "brand": "Tata",
            "category": "Staples", "gst_percent": 5, "unit": "kg",
            "mrp_paise": 2700, "stock_qty": 5, "low_stock_threshold": 6,
        },
        headers=staff,
    )
    assert again.status_code == 201, again.text
    assert again.json()["stock_qty"] == 45

    # a barcode owned by another supermarket is refused
    other_branch = next(
        b for s in client.get("/api/stores").json() for b in s["branches"] if b["id"] != me["branch_id"]
    )
    foreign = client.get(
        f"/api/products/search?branch_id={other_branch['id']}&q=&limit=1", headers=customer
    ).json()["items"][0]
    res = client.post(
        "/api/staff/products",
        json={
            "barcode": foreign["barcode"], "name": foreign["name"],
            "gst_percent": 5, "unit": "pc", "mrp_paise": 2000, "stock_qty": 4,
        },
        headers=staff,
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "barcode_taken"

    # and the fresh shelf stock can go on the branch's first offer
    offer = client.post(
        "/api/staff/offers",
        json=_offer_payload(
            {"name": "Salt Saver", "description": "", "offer_type": "percent",
             "product_ids": [row["product_id"]], "branch_id": None,
             "discount_percent": 8, "discount_paise": 0, "buy_qty": 0, "get_qty": 0,
             "combo_price_paise": 0, "priority": 60, "is_stackable": False,
             "max_discount_paise": None, "is_active": True},
        ),
        headers=staff,
    )
    assert offer.status_code == 201, offer.text
    assert offer.json()["branch_id"] == me["branch_id"]

    # the customer scanning the discounted item should see the discount
    client.post("/api/cart/select-branch", json={"branch_id": me["branch_id"]}, headers=customer)
    client.post("/api/cart/items", json={"barcode": "8900000000199", "qty": 2}, headers=customer)
    cart = client.get("/api/cart", headers=customer).json()
    assert cart["discount_total_paise"] > 0
    assert any(o["name"] == "Salt Saver" for o in cart["applied_offers"])