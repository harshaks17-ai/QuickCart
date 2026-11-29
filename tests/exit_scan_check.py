"""Reproduces the reported exit-scan bug and checks the fix.

The bug: the exit desk's camera reports the same QR on every frame, so the
single-use pass was consumed by scan #1 and scans #2..N came back as 409
"already used", overwriting the itemised basket with an error panel.

This script drives the real HTTP API exactly as the browser does and asserts:
  1. the first scan approves and returns the itemised basket,
  2. a repeat scan of the same code is refused with 409 (still correct), and
     the refusal still carries the basket so the desk can see the purchase,
  3. a fresh pass can still be verified afterwards (no lock-out),
  4. a store account cannot verify an exit at all.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
PASSWORD = "scan2go123"
fails: list[str] = []


def check(label: str, ok: bool, extra: str = "") -> None:
    print(("PASS  " if ok else "FAIL  ") + label + ((" " + extra) if extra else ""))
    if not ok:
        fails.append(label)


def req(path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Accept": "application/json"}
    if data:
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            if "json" in resp.headers.get("content-type", ""):
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def login(identifier):
    st, data = req("/api/auth/login", "POST", {"identifier": identifier, "password": PASSWORD})
    assert st == 200, (identifier, st, data)
    return data["access_token"], data["user"]


print("=== sign in ===")
cust, cust_user = login("customer@scan2go.test")
store, store_user = login("store@scan2go.test")
gate, gate_user = login("9000000005")
cashier, cashier_user = login("9000000006")
check("customer is a customer", cust_user["role"] == "customer", cust_user["role"])
check("store is store", store_user["role"] == "store", store_user["role"])
check("gate is gate", gate_user["role"] == "gate", gate_user["role"])
check("cashier is cashier", cashier_user["role"] == "cashier", cashier_user["role"])

branch_id = store_user["branch_id"]

print("\n=== customer scans items and pays ===")
st, cart = req("/api/cart/select-branch", "POST", {"branch_id": branch_id}, cust)
check("select branch", st == 200, str(cart)[:120])
# start from an empty basket: a barcode may only be scanned once per basket
req("/api/cart", "DELETE", None, cust)
st, found = req(f"/api/products/search?branch_id={branch_id}&q=&limit=3", "GET", None, cust)
codes = [i["barcode"] for i in found.get("items", [])][:3]
for c in codes:
    st, _ = req("/api/cart/items", "POST", {"barcode": c, "qty": 1}, cust)
    check("add " + c, st == 200)
st, cart = req("/api/cart", "GET", None, cust)
check("basket has items", cart["item_count"] == len(codes), str(cart.get("item_count")))
check("basket shows weight", cart.get("total_weight_g", 0) > 0, str(cart.get("total_weight_g")))

st, res = req("/api/checkout", "POST",
              {"payment_mode": "online", "idempotency_key": "exitchk-" + str(abs(hash(tuple(codes))))},
              cust)
check("checkout 200", st == 200, str(res)[:160])
order = res["order"]
pay = res["payment"]

import hashlib
import hmac
pid = "pay_exitchk_1"
sig = hmac.new(pay["signature_secret"].encode(),
               (pay["gateway_order_id"] + "|" + pid).encode(), hashlib.sha256).hexdigest()
st, paid = req("/api/checkout/confirm", "POST", {
    "gateway_order_id": pay["gateway_order_id"], "gateway_payment_id": pid,
    "gateway_signature": sig, "method": "upi"}, cust)
check("payment verified", st == 200 and paid["status"] == "paid", str(paid)[:120])
code = (paid.get("exit_token") or {}).get("code")
check("exit pass issued", bool(code))

print("\n=== the exit desk scans the pass ===")
st, first = req("/api/staff/exit/verify", "POST", {"code": code}, gate)
check("first scan approves", st == 200 and first.get("valid") is True, str(first)[:140])
check("scan shows the bill number", bool(first.get("bill_no")), str(first.get("bill_no")))
check("scan shows the customer", bool(first.get("customer_name")), str(first.get("customer_name")))
check("scan shows the itemised basket", len(first.get("items") or []) == len(codes),
      str(len(first.get("items") or [])) + " items")
check("scan shows the total", first.get("total_paise") == cart["total_paise"],
      str(first.get("total_paise")) + " vs " + str(cart["total_paise"]))
names = {i["name"] for i in first.get("items") or []}
check("basket lines match the scanned products", len(names) == len(codes), str(names))

print("\n=== the camera re-reports the same QR (the reported bug) ===")
for n in range(2, 7):
    st, again = req("/api/staff/exit/verify", "POST", {"code": code}, gate)
    check(f"repeat scan {n} refused", st == 409, str(st))
    check(f"repeat scan {n} still carries the basket",
          bool((again.get("error") or {}).get("details", {}).get("items")),
          str((again.get("error") or {}).get("code")))

print("\n=== a different customer is not locked out ===")
# the first basket became an order, so start a fresh one
st, _ = req("/api/cart/select-branch", "POST", {"branch_id": branch_id}, cust)
req("/api/cart", "DELETE", None, cust)
for c in codes:
    req("/api/cart/items", "POST", {"barcode": c, "qty": 1}, cust)
st, res2 = req("/api/checkout", "POST",
               {"payment_mode": "online", "idempotency_key": "exitchk2-" + str(abs(hash(tuple(codes))))},
               cust)
check("second checkout 200", st == 200 and "order" in res2, str(res2)[:160])
order2 = res2["order"]
pay2 = res2["payment"]
pid2 = "pay_exitchk_2"
sig2 = hmac.new(pay2["signature_secret"].encode(),
                (pay2["gateway_order_id"] + "|" + pid2).encode(), hashlib.sha256).hexdigest()
st, paid2 = req("/api/checkout/confirm", "POST", {
    "gateway_order_id": pay2["gateway_order_id"], "gateway_payment_id": pid2,
    "gateway_signature": sig2, "method": "upi"}, cust)
check("second payment verified", st == 200 and paid2["status"] == "paid", str(paid2)[:120])
code2 = (paid2.get("exit_token") or {}).get("code")
st, second = req("/api/staff/exit/verify", "POST", {"code": code2}, gate)
check("a fresh pass still verifies", st == 200 and second.get("valid") is True, str(second)[:140])
check("fresh pass shows its own basket", len(second.get("items") or []) == len(codes))

print("\n=== the store console cannot run either desk ===")
st, _ = req("/api/staff/exit/verify", "POST", {"code": code2}, store)
check("store blocked from the exit gate", st == 403, str(st))
st, _ = req("/api/staff/cash/confirm", "POST", {"order_no": "DM-AHM-01-O999999"}, store)
check("store blocked from the cash counter", st == 403, str(st))
st, _ = req("/api/staff/pending-cash", "GET", None, store)
check("store cannot read the cash queue", st == 403, str(st))
st, _ = req("/api/staff/exit/history", "GET", None, store)
check("store cannot read the gate history", st == 403, str(st))
st, _ = req("/api/staff/exit/verify", "POST", {"code": code2}, cashier)
check("cashier blocked from the exit gate", st == 403, str(st))
st, _ = req("/api/staff/cash/confirm", "POST", {"order_no": "DM-AHM-01-O999999"}, gate)
check("gate blocked from the cash counter", st == 403, str(st))

print("\n=== gate history lists the approved exits ===")
st, hist = req("/api/staff/exit/history?limit=10", "GET", None, gate)
check("gate can read its history", st == 200, str(st))
check("history has the approved exits", len(hist) >= 2, str(len(hist)))

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("EXIT SCAN CHECKS PASSED")
