"""Checks that the exit QR on the customer's screen matches the live pass.

The QR image encodes the pass's short code (S2GO1:<jti>), not the long
signed payload shown as text. A stale token relationship would leave the
image encoding an old jti, so the gate would scan a code the server no
longer knows and answer "invalid exit pass".

This drives the real endpoints, reads the live jti from the database and
checks that what the gate scans is what the customer is holding.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import connect_db  # noqa: E402
from app.models.enums import ExitTokenStatus  # noqa: E402
from app.models.order import Order  # noqa: E402

# same database the running server uses (.env MONGODB_DB)
connect_db()

BASE = "http://127.0.0.1:8000"
PASSWORD = "scan2go123"
fails: list[str] = []


def check(label, ok, extra=""):
    print(("PASS  " if ok else "FAIL  ") + label + ((" " + extra) if extra else ""))
    if not ok:
        fails.append(label)


def req(path, method="GET", body=None, token=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Accept": "application/json"}
    if data:
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            blob = resp.read()
            if raw:
                return resp.status, blob
            return resp.status, (json.loads(blob) if "json" in resp.headers.get("content-type", "") else blob)
    except urllib.error.HTTPError as e:
        blob = e.read()
        if raw:
            return e.code, blob
        try:
            return e.code, json.loads(blob)
        except Exception:
            return e.code, blob


def login(identifier):
    st, d = req("/api/auth/login", "POST", {"identifier": identifier, "password": PASSWORD})
    if st != 200:
        raise SystemExit(f"login {identifier} failed: {st} {d}")
    return d["access_token"], d["user"]


def live_token(order_id: str):
    """The token the server currently holds for this order."""
    order = Order.objects(id=order_id).first()
    token = order.exit_token if order else None
    if token is None:
        return None
    return token.jti, token.status.value


def expire_token(order_id: str) -> None:
    """Age the pass so the renewal path can be exercised."""
    naive_now = datetime.now(timezone.utc).replace(tzinfo=None)
    updated = Order.objects(id=order_id).update(
        set__exit_token__expires_at=naive_now - timedelta(minutes=5)
    )
    if not updated:
        raise SystemExit(f"no order {order_id} with an exit pass found")


cust, cu = login("customer@scan2go.test")
store, su = login("store@scan2go.test")
gate, _ = login("9000000005")
bid = su["branch_id"]


def place_order() -> str:
    req("/api/cart/select-branch", "POST", {"branch_id": bid}, cust)
    # start from an empty basket: a barcode may only be scanned once per basket
    req("/api/cart", "DELETE", None, cust)
    _, found = req(f"/api/products/search?branch_id={bid}&q=&limit=2", "GET", None, cust)
    codes = [i["barcode"] for i in found.get("items", [])][:2]
    for c in codes:
        req("/api/cart/items", "POST", {"barcode": c, "qty": 1}, cust)
    st, res = req("/api/checkout", "POST",
                  {"payment_mode": "online", "idempotency_key": "qrchk-" + str(time.time())}, cust)
    pay = res["payment"]
    pid = "pay_qrcheck_1"
    sig = hmac.new(pay["signature_secret"].encode(),
                   (pay["gateway_order_id"] + "|" + pid).encode(), hashlib.sha256).hexdigest()
    st, paid = req("/api/checkout/confirm", "POST", {
        "gateway_order_id": pay["gateway_order_id"], "gateway_payment_id": pid,
        "gateway_signature": sig, "method": "upi"}, cust)
    assert st == 200, (st, paid)
    return paid["order_id"]


print("=== the customer holds a pass and the gate scans the QR ===")
oid = place_order()
row = live_token(oid)
check("the server holds an active pass", bool(row) and row[1] == ExitTokenStatus.ACTIVE.value, str(row))
jti1 = row[0]

st, png1 = req(f"/api/orders/{oid}/exit-qr.png", "GET", None, cust, raw=True)
check("QR image served", st == 200 and png1[:4] == b"\x89PNG", str(st))

short1 = "S2GO1:" + jti1
st, v1 = req("/api/staff/exit/verify", "POST", {"code": short1}, gate)
check("the code inside the QR verifies at the gate", st == 200 and v1.get("valid") is True, str(v1)[:140])
check("the gate sees the itemised basket", len(v1.get("items") or []) == 2,
      str(len(v1.get("items") or [])) + " items")
check("the gate sees the total", v1.get("total_paise", 0) > 0, str(v1.get("total_paise")))

print("\n=== a used pass cannot be renewed ===")
st, d = req(f"/api/orders/{oid}/exit-pass", "POST", {}, cust)
check("renewing a used pass is refused", st == 409, str(st))
check("the refusal explains itself",
      (d.get("error", {}).get("code") == "exit_token_used"), str(d.get("error", {}).get("code")))

print("\n=== an expired pass is renewed, and the QR follows ===")
oid2 = place_order()
row2 = live_token(oid2)
jti_old = row2[0]
expire_token(oid2)

st, refreshed = req(f"/api/orders/{oid2}/exit-pass", "POST", {}, cust)
check("the expired pass is renewed", st == 200, str(refreshed)[:140])
row2b = live_token(oid2)
check("the renewed pass has a new jti", row2b and row2b[0] != jti_old, str(row2b))
check("the renewed pass is active", row2b and row2b[1] == ExitTokenStatus.ACTIVE.value, str(row2b))

st, png2 = req(f"/api/orders/{oid2}/exit-qr.png?t=2", "GET", None, cust, raw=True)
check("QR re-served after the renewal", st == 200 and png2[:4] == b"\x89PNG", str(st))
check("the QR image changed with the pass", png2 != png1)

short2 = "S2GO1:" + row2b[0]
st, v2 = req("/api/staff/exit/verify", "POST", {"code": short2}, gate)
check("the renewed QR's code verifies at the gate", st == 200 and v2.get("valid") is True, str(v2)[:140])
check("the renewed pass shows its basket", len(v2.get("items") or []) == 2)

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("QR REFRESH CHECKS PASSED")
