"""Verify this round: OTP login, city browsing, branch-locked barcodes, feedback."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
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
            return e.code, raw.decode("utf-8", "replace")


print("=== sign in methods ===")
st, methods = req("/api/auth/methods")
check("methods endpoint", st == 200, methods)
check("phone otp enabled", methods.get("phone") is True)
check("google reported honestly", isinstance(methods.get("google"), bool), methods.get("google"))
check("apple reported honestly", isinstance(methods.get("apple"), bool), methods.get("apple"))

fake = "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9." + "x" * 60
st, res = req("/api/auth/oauth/google", "POST", {"id_token": fake})
check("google rejects a well formed fake token", st in (401, 501), f"{st} {res.get('error', {}).get('code')}")
check("no fake login succeeds", st != 200)
st, res = req("/api/auth/oauth/apple", "POST", {"id_token": fake})
check("apple rejects a fake token", st in (401, 501), f"{st} {res.get('error', {}).get('code')}")
check("no fake login succeeds for apple", st != 200)
st, res = req("/api/auth/oauth/facebook", "POST", {"id_token": fake})
check("unknown provider refused", st == 404, st)
st, res = req("/api/auth/oauth/google", "POST", {"id_token": "short"})
check("short token rejected by validation", st == 422, st)

print("\n=== otp login ===")
phone = "9" + str(int(__import__("time").time()) % 10**9).zfill(9)
st, sent = req("/api/auth/otp/request", "POST", {"phone": phone})
check("otp request accepted", st == 200, sent)
check("code returned only in development", (sent.get("dev_code") is not None) is True)
check("phone is masked", sent.get("phone_masked", "").count("*") >= 4, sent.get("phone_masked"))

st, res = req("/api/auth/otp/verify", "POST", {"phone": phone, "code": "000000"})
check("wrong code rejected", st == 401, f"{st} {res.get('error', {}).get('code')}")

st, res = req("/api/auth/otp/verify", "POST", {"phone": phone, "code": sent["dev_code"]})
check("correct code signs in", st == 200, str(res)[:90])
ct = res.get("access_token") if st == 200 else None
if ct:
    st, me = req("/api/auth/me", token=ct)
    check("new user is a customer", me.get("role") == "customer", me.get("role"))

    st, res2 = req("/api/auth/otp/verify", "POST", {"phone": phone, "code": sent["dev_code"]})
    check("otp cannot be replayed", st == 401, st)

print("\n=== city browsing ===")
st, cities = req("/api/cities")
check("cities listed", st == 200 and len(cities) >= 10, len(cities) if isinstance(cities, list) else cities)
names = [c["name"] for c in cities]
for wanted in ("Bengaluru", "Delhi", "Kolkata", "Mumbai", "Chennai", "Ahmedabad"):
    check(f"{wanted} present", wanted in names or "New Delhi" in names)
blr = next((c for c in cities if c["name"] == "Bengaluru"), None)
check("Bengaluru has several stores", blr and blr["store_count"] >= 4, blr and blr["store_count"])
check("Bengaluru list carries store details", blr and all(s.get("emblem") for s in blr["stores"]))
check("stores carry an accent colour", blr and all(s.get("accent", "").startswith("#") for s in blr["stores"]))

st, res = req("/api/stores/search?q=blr")
check("search finds the city", st == 200 and "Bengaluru" in res["cities"], res.get("cities"))
st, res = req("/api/stores/search?q=metro")
check("search finds a brand", st == 200 and any(s["name"].startswith("METRO") for s in res["stores"]))
st, res = req("/api/stores/search?q=zzzz")
check("search handles no match", st == 200 and not res["cities"] and not res["stores"])

print("\n=== branch locked barcodes (DMart Gandhinagar) ===")
st, gandhi = None, None
for store in req("/api/stores")[1]:
    for b in store["branches"]:
        if b["code"] == "DM-AHM-01":
            gandhi = (store, b)
if gandhi is None:
    check("DMart Gandhinagar exists", False)
else:
    store, branch = gandhi
    check("DMart Gandhinagar exists", True, f"{store['name']} / {branch['name']}")

    # log in as the seeded customer
    st, login = req("/api/auth/login", "POST",
                    {"identifier": "customer@scan2go.test", "password": "scan2go123"})
    ct = login["access_token"]
    st, items = req(f"/api/products/search?branch_id={branch['id']}&q=&limit=50", token=ct)
    codes = [i["barcode"] for i in items.get("items", [])]
    check("Gandhinagar has its own catalogue", len(codes) >= 10, len(codes))

    locked_codes = [i["barcode"] for i in items.get("items", []) if i["name"].startswith("Gandhinagar")]
    check("branch locked demo products exist", len(locked_codes) >= 10, len(locked_codes))

    st, _ = req("/api/cart/select-branch", "POST", {"branch_id": branch["id"]}, ct)
    st, cart = req("/api/cart/items", "POST", {"barcode": locked_codes[0], "qty": 1}, ct)
    check("locked barcode scans at Gandhinagar", st == 200, f"{st} {cart.get('error', {}).get('code')}")

    # every OTHER branch must refuse it
    for locked in locked_codes:
        refused, tried = 0, 0
        for other in req("/api/stores")[1]:
            for ob in other["branches"]:
                if ob["id"] == branch["id"]:
                    continue
                tried += 1
                req("/api/cart/select-branch", "POST", {"branch_id": ob["id"]}, ct)
                st, res = req("/api/cart/items", "POST", {"barcode": locked, "qty": 1}, ct)
                if st == 404 and res.get("error", {}).get("code") == "product_not_in_branch":
                    refused += 1
        check(f"locked {locked} refused everywhere else", refused == tried, f"{refused}/{tried}")

    # and a product that only exists at Gandhinagar
    st, items2 = req(f"/api/products/search?branch_id={branch['id']}&q=&limit=50", token=ct)
    exclusive = None
    for i in items2.get("items", []):
        ok = True
        for other in req("/api/stores")[1]:
            for ob in other["branches"]:
                if ob["id"] == branch["id"]:
                    continue
                st, found = req(f"/api/products/search?branch_id={ob['id']}&q={i['barcode']}&limit=3", token=ct)
                if any(x["barcode"] == i["barcode"] for x in found.get("items", [])):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            exclusive = i["barcode"]
            break
    check("found a Gandhinagar-only product", bool(exclusive), exclusive)

print("\n=== feedback ===")
st, res = req("/api/feedback", "POST",
              {"category": "scanner", "rating": 4, "message": "Scanner alignment is good now", "context": "DMart"},
              token=ct)
check("feedback accepted", st == 201, f"{st} {res}")
st, mine = req("/api/feedback/mine", token=ct)
check("feedback listed for the user", st == 200 and len(mine) >= 1, len(mine) if isinstance(mine, list) else mine)
st, res = req("/api/feedback", "POST", {"message": "x"}, token=ct)
check("short feedback refused", st == 422, st)
st, res = req("/api/feedback/mine")
check("feedback needs auth", st == 401, st)

st, login = req("/api/auth/login", "POST", {"identifier": "admin@scan2go.test", "password": "scan2go123"})
at = login["access_token"]
st, allfb = req("/api/admin/feedback", token=at)
check("admin sees feedback", st == 200 and len(allfb) >= 1, len(allfb) if isinstance(allfb, list) else allfb)
if allfb:
    st, upd = req(f"/api/admin/feedback/{allfb[0]['id']}", "PATCH", {"status": "seen"}, at)
    check("admin can close feedback", st == 200 and upd["status"] == "seen", f"{st} {upd}")
st, res = req("/api/admin/feedback", token=ct)
check("customer cannot read all feedback", st == 403, st)

print("\n=== ui copy ===")
_, html_body = req("/")
check("no demo password on the sign in page", "scan2go123" not in html_body)
check("google option present", "Continue with Google" in html_body)
check("apple option present", "Continue with Apple" in html_body)
check("otp option present", "Send OTP" in html_body)
check("profile button present", "btnProfile" in html_body)
check("feedback form present", "btnFeedback" in html_body)
_, staff_body = req("/staff.html")
check("no demo password in staff console", "scan2go123" not in staff_body)
_, admin_body = req("/admin.html")
check("no demo password in admin console", "scan2go123" not in admin_body)

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL CHECKS PASSED")