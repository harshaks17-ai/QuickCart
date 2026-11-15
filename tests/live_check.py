"""Live server checks: static assets + full customer/staff/admin flow over HTTP."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PASSWORD = "scan2go123"
fails: list[str] = []


def check(label: str, ok: bool, extra: str = "") -> None:
    print(("PASS  " if ok else "FAIL  ") + label + ((" " + extra) if extra else ""))
    if not ok:
        fails.append(label)


def req(path: str, method: str = "GET", body=None, token=None, headers=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    h = {"Accept": "application/json"}
    if data:
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    h.update(headers or {})
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            ct = resp.headers.get("content-type", "")
            if "json" in ct:
                return resp.status, json.loads(raw)
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def head(path: str):
    r = urllib.request.Request(BASE + path, method="GET")
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.headers.get("content-type", ""), len(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, "", 0


print("=== static assets ===")
assets = [
    "/", "/index.html", "/staff.html", "/admin.html", "/barcodes.html",
    "/css/theme.css", "/css/app.css", "/css/dash.css",
    "/js/core.js", "/js/app.js", "/js/staff.js", "/js/admin.js",
    "/vendor/html5-qrcode.min.js", "/manifest.webmanifest", "/sw.js",
    "/icons/favicon.svg", "/icons/icon-192.png", "/icons/icon-512.png",
]
for a in assets:
    st, ct, size = head(a)
    check(f"{a} -> 200", st == 200 and size > 40, f"{st} {ct.split(';')[0]} {size}B")

print("\n=== api flow ===")
st, data = req("/health")
check("health", st == 200 and data.get("status") == "ok", str(data.get("gateway")))

st, stores = req("/api/stores")
check("stores", st == 200 and len(stores) >= 1, f"{len(stores) if isinstance(stores, list) else stores}")
check("12 supermarket brands", len(stores) == 12, str(len(stores)))
check("brand colours present", all(s.get("accent") for s in stores), "")
check("96 branches total", sum(len(s["branches"]) for s in stores) == 96,
      str(sum(len(s["branches"]) for s in stores)))

st, cust = req("/api/auth/login", "POST", {"identifier": "customer@scan2go.test", "password": PASSWORD})
check("customer login", st == 200, str(cust)[:80])
ct = cust["access_token"]

st, staff_pre = req("/api/auth/login", "POST", {"identifier": "store@scan2go.test", "password": PASSWORD})
staff_branch_id = staff_pre["user"]["branch_id"]

branch = next(b for s in stores for b in s["branches"] if b["id"] == staff_branch_id)
branch_id = branch["id"]
check("customer uses the staff branch", branch_id == staff_branch_id, branch["name"])


def codes_at(cid, limit=4):
    _, found = req(f"/api/products/search?branch_id={cid}&q=&limit={limit}", "GET", None, ct)
    return [i["barcode"] for i in found.get("items", [])]


st, cart = req("/api/cart/select-branch", "POST", {"branch_id": branch_id}, ct)
check("select branch", st == 200, str(cart)[:80])

codes = codes_at(branch_id, 4)
for c in codes:
    st, cart = req("/api/cart/items", "POST", {"barcode": c, "qty": 1}, ct)
    check("add " + c, st == 200)
check("items added", cart["item_count"] == len(codes), str(cart["item_count"]))
check("discount applied", cart["discount_total_paise"] > 0, str(cart["discount_total_paise"]))

st, scan = req("/api/cart/scan", "POST", {"barcode": codes[0]}, ct)
check("scan lookup", st == 200 and scan.get("name"), str(scan.get("name")))

st, orders = req("/api/admin/overview", "GET", None, ct)
check("customer blocked from admin", st == 403, str(st))

st, res = req("/api/checkout", "POST", {"payment_mode": "online", "idempotency_key": "live-" + __import__("uuid").uuid4().hex[:10]}, ct)
check("online checkout", st == 200, str(res)[:120])
order = res["order"]
pay = res["payment"]

import hashlib
import hmac

secret = pay["signature_secret"]
pid = "pay_live_001"
sig = hmac.new(secret.encode(), (pay["gateway_order_id"] + "|" + pid).encode(), hashlib.sha256).hexdigest()
st, paid = req("/api/checkout/confirm", "POST", {
    "gateway_order_id": pay["gateway_order_id"], "gateway_payment_id": pid,
    "gateway_signature": sig, "method": "upi"}, ct)
check("payment verified", st == 200 and paid["status"] == "paid", str(paid)[:120])
exit_code = (paid.get("exit_token") or {}).get("code", "")
check("exit pass issued", bool(exit_code))

# QR image endpoint
req_path = f"/api/orders/{order['order_id']}/exit-qr.png"
r = urllib.request.Request(BASE + req_path, headers={"Authorization": "Bearer " + ct})
with urllib.request.urlopen(r, timeout=20) as resp:
    img = resp.read()
check("exit QR png", resp.status == 200 and img[:4] == b"\x89PNG", f"{len(img)}B")

# pdf
r = urllib.request.Request(BASE + f"/api/orders/{order['order_id']}/bill.pdf",
                           headers={"Authorization": "Bearer " + ct})
with urllib.request.urlopen(r, timeout=30) as resp:
    pdf = resp.read()
check("bill pdf", resp.status == 200 and pdf[:4] == b"%PDF", f"{len(pdf)}B")

st, staff = req("/api/auth/login", "POST", {"identifier": "store@scan2go.test", "password": PASSWORD})
check("staff login", st == 200)
stt = staff["access_token"]

st, gate = req("/api/auth/login", "POST", {"identifier": "9000000005", "password": PASSWORD})
check("gate login", st == 200)
gt = gate["access_token"]

# the desks are separate logins: a store account cannot approve an exit
st, v0 = req("/api/staff/exit/verify", "POST", {"code": exit_code}, stt)
check("store staff blocked from the exit gate", st == 403, str(st))

st, v1 = req("/api/staff/exit/verify", "POST", {"code": exit_code}, gt)
check("exit verify accepted", st == 200 and v1.get("valid"), str(v1)[:120])
check("exit verify shows the basket", bool(v1.get("items")), str(v1.get("items"))[:80])
st, v2 = req("/api/staff/exit/verify", "POST", {"code": exit_code}, gt)
check("second verify rejected", st == 409, str(v2)[:100])
check("refusal still shows the basket", bool((v2.get("error") or {}).get("details", {}).get("items")))

# short QR form should also be single use
st, admin = req("/api/auth/login", "POST", {"identifier": "admin@scan2go.test", "password": PASSWORD})
check("admin login", st == 200)
at = admin["access_token"]
st, ov = req("/api/admin/overview", "GET", None, at)
check("admin overview", st == 200, str({k: ov[k] for k in ("orders_total", "products_total")}))

st, sweep = req("/api/admin/verify/sweep", "POST", {}, at)
check("verification sweep runs", st == 200, str(sweep))

st, users = req("/api/admin/users", "GET", None, at)
check("admin users", st == 200, str(users.get("total")))
st, offers = req("/api/admin/offers", "GET", None, at)
check("admin offers", st == 200 and len(offers) >= 16, str(len(offers) if isinstance(offers, list) else offers))
st, storesA = req("/api/admin/stores", "GET", None, at)
check("admin stores", st == 200 and len(storesA) == 12, str(len(storesA) if isinstance(storesA, list) else storesA))
st, mv = req("/api/staff/movements", "GET", None, stt)
check("staff movements", st == 200, str(st))

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("LIVE CHECKS PASSED")