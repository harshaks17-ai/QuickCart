"""Verify the redesign claims: per-store catalogues, cross-brand rejection,
supermarket dashboard writes, and the new UI endpoints."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PASSWORD = "scan2go123"
fails: list[str] = []


def check(label, ok, extra=""):
    print(("PASS  " if ok else "FAIL  ") + label + (("  " + str(extra)) if extra else ""))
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
            ct = resp.headers.get("content-type", "")
            if "json" in ct:
                return resp.status, json.loads(raw)
            return resp.status, raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


_, stores = req("/api/stores")
print("=== brand catalogue ===")
check("8 supermarket brands", len(stores) == 8, [s["name"] for s in stores])
check("each brand has an accent colour", all(s.get("accent", "").startswith("#") for s in stores))
check("25 locations", sum(len(s["branches"]) for s in stores) == 25)
check("every location has a pincode", all(b["pincode"] for s in stores for b in s["branches"]))

_, admin_login = req("/api/auth/login", "POST", {"identifier": "admin@scan2go.test", "password": PASSWORD})
at = admin_login["access_token"]
_, cust_login = req("/api/auth/login", "POST", {"identifier": "customer@scan2go.test", "password": PASSWORD})
ct = cust_login["access_token"]

# every brand must expose its own catalogue through the public search endpoint
print("\n=== per-store catalogue ===")
for store in stores:
    branch = store["branches"][0]
    st, found = req(f"/api/products/search?branch_id={branch['id']}&q=&limit=5", token=ct)
    names = [i["name"] for i in found.get("items", [])]
    check(f"{store['name']}: searchable catalogue", st == 200 and len(names) >= 3, f"{len(names)} items")
    st, offers = req(f"/api/offers?branch_id={branch['id']}", token=ct)
    check(f"{store['name']}: has offers", len(offers) >= 1, len(offers))
    check(f"{store['name']}: offers are scoped to this brand", len(offers) <= 5, len(offers))

# barcodes must not leak across brands
print("\n=== brand isolation ===")
dmart = next(s for s in stores if s["name"] == "DMart")
bigb = next(s for s in stores if s["name"] == "Big Bazaar")
_, dm = req(f"/api/products/search?branch_id={dmart['branches'][0]['id']}&q=&limit=1", token=ct)
_, bb = req(f"/api/products/search?branch_id={bigb['branches'][0]['id']}&q=&limit=1", token=ct)
dm_code = dm["items"][0]["barcode"]
st, _ = req("/api/cart/select-branch", "POST", {"branch_id": bigb["branches"][0]["id"]}, ct)
st, res = req("/api/cart/items", "POST", {"barcode": dm_code, "qty": 1}, ct)
check("DMart barcode rejected at Big Bazaar", st == 404, f"{st} {res}")
st, res = req("/api/cart/scan", "POST", {"barcode": dm_code}, ct)
check("scan of foreign barcode rejected", st == 404, res.get("error", {}).get("code"))

# the supermarket dashboard writes product details
print("\n=== supermarket dashboard writes ===")
new_barcode = "890" + str(700000 + (hash(store["code"]) % 90000))[:9] + "0"
st, created = req("/api/admin/products", "POST", {
    "supermarket_id": dmart["id"],
    "barcode": new_barcode[:13],
    "name": "Dashboard Test Granola 500 g",
    "brand": "TestBrand", "category": "Breakfast", "hsn_code": "1904",
    "gst_percent": 5, "unit": "pc", "mrp_paise": 19900, "image_hue": 28, "is_active": True,
}, token=at)
check("product created for a supermarket", st == 201, created)
pid = created.get("product_id") if isinstance(created, dict) else None

st, listed = req(f"/api/admin/products/{pid}/list", "POST", {
    "branch_id": dmart["branches"][0]["id"], "price_paise": 18500, "stock_qty": 40,
}, token=at)
check("dashboard listed it at its own branch", st == 201, listed)

st, wrong = req(f"/api/admin/products/{pid}/list", "POST", {
    "branch_id": bigb["branches"][0]["id"], "price_paise": 18500, "stock_qty": 5,
}, token=at)
check("listing at another brand is refused", st == 409, f"{st} {wrong}")

# and it must now be scannable at the DMart branch with the dashboard price
st, _ = req("/api/cart/select-branch", "POST", {"branch_id": dmart["branches"][0]["id"]}, ct)
st, cart = req("/api/cart/items", "POST", {"barcode": new_barcode[:13], "qty": 1}, ct)
check("new product scans at its brand", st == 200, cart.get("lines", [{}])[0].get("name") if st == 200 else cart)
if st == 200:
    line = cart["lines"][0]
    check("dashboard price is charged", line["unit_price_paise"] == 18500, line["unit_price_paise"])
    check("GST applied from dashboard value", line["gst_percent"] == 5, line["gst_percent"])

st, _ = req("/api/admin/products", "POST", {
    "supermarket_id": None, "barcode": "8909999999999", "name": "Orphan", "brand": "", "category": "x",
    "hsn_code": "", "gst_percent": 5, "unit": "pc", "mrp_paise": 100, "image_hue": 0, "is_active": True,
}, token=at)
check("product without a brand is refused", st == 404, st)

print("\n=== ui assets ===")
for path, needle in (
    ("/index.html", "splash"),
    ("/index.html", "brand-grid"),
    ("/index.html", "scanner-half"),
    ("/index.html", "cart-half"),
    ("/css/theme.css", "Daylight"),
    ("/manifest.webmanifest", "Scan2Go"),
):
    st, body = req(path)
    text = body if isinstance(body, str) else json.dumps(body)
    check(f"{path} contains {needle!r}", st == 200 and needle in text)

_, barcodes = req("/barcodes.html")
missing = [s["name"] for s in stores if s["name"] not in barcodes and s["name"].replace("&", "&amp;") not in barcodes]
check("barcode sheet has a section per brand", not missing, missing)

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL REDESIGN CHECKS PASSED")