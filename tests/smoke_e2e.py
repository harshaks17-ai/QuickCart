"""End-to-end smoke test: signup -> branch -> scan -> offer -> pay -> bill -> exit verify."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-for-smoke-run-only-0123456789"
os.environ["SEED_ON_STARTUP"] = "false"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tempfile.gettempdir()) / 'scan2go_smoke.db').as_posix()}"
os.environ["RAZORPAY_KEY_ID"] = ""
os.environ["RAZORPAY_KEY_SECRET"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.payments import expected_signature  # noqa: E402

PASSWORD = "scan2go123"


def codes_at(client, branch_id: str, headers, limit: int = 4) -> list:
    found = client.get(f"/api/products/search?branch_id={branch_id}&q=&limit={limit}", headers=headers).json()
    return [i["barcode"] for i in found.get("items", [])]


def banner(msg: str) -> None:
    print(f"\n=== {msg} ===")


def main() -> int:
    db_file = engine.url.database
    Path(db_file).unlink(missing_ok=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        # the app ships with an empty catalogue; this walkthrough needs barcodes
        seed(db, with_products=True)

    failures: list[str] = []

    def check(label: str, cond: bool, extra: str = "") -> None:
        print(f"{'PASS' if cond else 'FAIL'}  {label} {extra}")
        if not cond:
            failures.append(label)

    with TestClient(app) as client:
        banner("health")
        r = client.get("/health")
        check("health 200", r.status_code == 200, r.text[:120])

        banner("auth")
        r = client.post(
            "/api/auth/signup",
            json={"full_name": "Test Buyer", "phone": "9123456780", "password": "testpass123"},
        )
        check("signup 201", r.status_code == 201, r.text[:200])
        tokens = r.json()
        auth = {"Authorization": f"Bearer {tokens['access_token']}"}
        refresh = tokens["refresh_token"]

        r = client.post("/api/auth/login", json={"identifier": "9123456780", "password": "testpass123"})
        check("login 200", r.status_code == 200, r.text[:160])
        auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
        refresh = r.json()["refresh_token"]

        r = client.post("/api/auth/login", json={"identifier": "9123456780", "password": "wrongpass"})
        check("bad password rejected", r.status_code == 401, r.text[:120])

        r = client.post("/api/auth/refresh", json={"refresh_token": refresh})
        check("refresh 200", r.status_code == 200, r.text[:120])

        banner("stores + branch")
        r = client.get("/api/stores")
        check("stores 200", r.status_code == 200, r.text[:120])
        stores = r.json()
        branch = None
        for _s in stores:
            for _b in _s["branches"]:
                if _b.get("code") == "DM-AHM-01":
                    branch = _b
                    break
            if branch:
                break
        if branch is None:
            branch = stores[0]["branches"][0]
        branch_id = branch["id"]
        check("supermarket brands seeded", len(stores) >= 8, f"got {len(stores)}")
        check("locations seeded", sum(len(s["branches"]) for s in stores) >= 25, "")

        r = client.post("/api/cart/select-branch", json={"branch_id": branch_id}, headers=auth)
        check("select branch 200", r.status_code == 200, r.text[:200])
        cart = r.json()
        check("cart empty", cart["item_count"] == 0)

        banner("scan + cart")
        barcodes = codes_at(client, branch_id, auth, 5)
        last = None
        for bc in barcodes:
            r = client.post("/api/cart/items", json={"barcode": bc, "qty": 1}, headers=auth)
            if r.status_code != 200:
                check(f"add {bc}", False, r.text[:200])
                continue
            last = r.json()
        cart = last or {}
        check("5 items in cart", cart.get("item_count") == 5, f"got {cart.get('item_count')}")
        check("offers applied", len(cart.get("applied_offers", [])) >= 1, str(cart.get("applied_offers")))
        check("gst breakup present", len(cart.get("gst_breakup", [])) >= 1)
        check("totals positive", cart.get("total_paise", 0) > 0, str(cart.get("total_paise")))

        r = client.post("/api/cart/scan", json={"barcode": "8900000000000"}, headers=auth)
        check("unknown barcode 404", r.status_code == 404, r.text[:140])

        first = cart["lines"][0]
        r = client.put(f"/api/cart/items/{first['product_id']}", json={"qty": 2}, headers=auth)
        check("qty update 200", r.status_code == 200, r.text[:160])
        check("qty is 2", any(l["qty"] == 2 for l in r.json()["lines"]))

        r = client.post("/api/cart/items/remove", json={"product_id": first["product_id"]}, headers=auth)
        check("remove 200", r.status_code == 200, r.text[:160])
        check("qty reset after remove", all(l["qty"] != 2 for l in r.json()["lines"]))

        banner("cash order")
        r = client.post(
            "/api/checkout",
            json={"payment_mode": "cash", "idempotency_key": "cash-key-0001"},
            headers=auth,
        )
        check("cash checkout 200", r.status_code == 200, r.text[:240])
        cash_order = r.json()["order"]
        check("cash pending", cash_order["status"] == "cash_pending", cash_order["status"])
        check("no exit pass before payment", cash_order["exit_token"] is None)

        banner("online payment (simulated gateway)")
        r = client.post("/api/cart/select-branch", json={"branch_id": branch_id}, headers=auth)
        check("new cart after checkout", r.status_code == 200 and r.json()["item_count"] == 0, r.text[:160])
        for bc in codes_at(client, branch_id, auth, 3):
            client.post("/api/cart/items", json={"barcode": bc, "qty": 1}, headers=auth)

        r = client.post(
            "/api/checkout",
            json={"payment_mode": "online", "idempotency_key": "online-key-0001"},
            headers=auth,
        )
        check("online checkout 200", r.status_code == 200, r.text[:240])
        body = r.json()
        order = body["order"]
        pay = body["payment"]
        check("gateway simulated", pay["simulated"] is True, str(pay.get("gateway")))

        payment_id = "pay_test_123456"
        signature = expected_signature(pay["gateway_order_id"], payment_id, pay["signature_secret"])
        r = client.post(
            "/api/checkout/confirm",
            json={
                "gateway_order_id": pay["gateway_order_id"],
                "gateway_payment_id": payment_id,
                "gateway_signature": "deadbeef" * 8,
                "method": "upi",
            },
            headers=auth,
        )
        check("bad signature rejected", r.status_code == 402, r.text[:160])

        r = client.post(
            "/api/checkout/confirm",
            json={
                "gateway_order_id": pay["gateway_order_id"],
                "gateway_payment_id": payment_id,
                "gateway_signature": signature,
                "method": "upi",
            },
            headers=auth,
        )
        check("payment confirm 200", r.status_code == 200, r.text[:260])
        paid = r.json()
        check("order paid", paid["status"] == "paid", paid["status"])
        check("bill issued", paid["bill"] is not None, str(paid.get("bill")))
        exit_code = (paid.get("exit_token") or {}).get("code")
        check("exit pass issued", bool(exit_code))

        r = client.post(
            "/api/checkout/confirm",
            json={
                "gateway_order_id": pay["gateway_order_id"],
                "gateway_payment_id": payment_id,
                "gateway_signature": signature,
                "method": "upi",
            },
            headers=auth,
        )
        check("duplicate confirm is idempotent", r.status_code == 200, r.text[:160])
        check("stock not double-deducted", r.json()["total_paise"] == paid["total_paise"])

        banner("bill pdf + history")
        r = client.get(f"/api/orders/{paid['order_id']}/bill.pdf", headers=auth)
        check("pdf 200", r.status_code == 200, str(r.status_code))
        check("pdf magic bytes", r.content[:4] == b"%PDF", str(r.content[:8]))

        r = client.get("/api/orders", headers=auth)
        check("orders list 200", r.status_code == 200, r.text[:140])
        check("2 orders listed", len(r.json()["orders"]) == 2, str(len(r.json()["orders"])))

        banner("staff: verify exit once, then reject")
        r = client.post("/api/auth/login", json={"identifier": "9000000005", "password": PASSWORD})
        gate_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r = client.post("/api/auth/login", json={"identifier": "store@scan2go.test", "password": PASSWORD})
        staff_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r = client.post("/api/auth/login", json={"identifier": "9000000006", "password": PASSWORD})
        cashier_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}

        inv_now = client.get("/api/staff/inventory", headers=staff_auth).json()
        any_barcode = inv_now["items"][0]["barcode"]
        r = client.post("/api/staff/inventory/restock", json={"barcode": any_barcode, "quantity": 5}, headers=staff_auth)
        check("restock 200", r.status_code == 200, r.text[:160])

        # the gate desk and the cash counter are separate logins
        r = client.post("/api/staff/exit/verify", json={"code": exit_code}, headers=staff_auth)
        check("store staff blocked from the exit gate", r.status_code == 403, r.text[:120])

        r = client.post("/api/staff/exit/verify", json={"code": exit_code}, headers=gate_auth)
        check("exit verify 200", r.status_code == 200, r.text[:200])
        check("bill number shown", r.json().get("bill_no") is not None)
        check("purchased items shown", bool(r.json().get("items")))

        r = client.post("/api/staff/exit/verify", json={"code": exit_code}, headers=gate_auth)
        check("second verify rejected", r.status_code == 409, r.text[:160])
        check("refusal still shows the basket", bool(r.json()["error"].get("details", {}).get("items")))

        banner("staff: cash confirm")
        r = client.post("/api/staff/cash/confirm", json={"order_no": cash_order["order_no"]}, headers=staff_auth)
        check("store staff blocked from the cash counter", r.status_code == 403, r.text[:120])

        r = client.post("/api/staff/cash/confirm", json={"order_no": cash_order["order_no"]}, headers=cashier_auth)
        check("cash confirm 200", r.status_code == 200, r.text[:200])
        check("cash exit pass issued", bool(r.json().get("exit_code")))

        banner("staff: inventory + top sellers")
        r = client.get("/api/staff/inventory", headers=staff_auth)
        check("inventory 200", r.status_code == 200, r.text[:140])
        inv = r.json()
        check("inventory has rows", inv["total_skus"] > 10, str(inv.get("total_skus")))
        check("units sold recorded", any(i["units_sold"] > 0 for i in inv["items"]))

        r = client.get("/api/staff/top-sellers", headers=staff_auth)
        check("top sellers 200", r.status_code == 200, r.text[:140])
        check("top sellers listed", len(r.json()) >= 1)

        r = client.get("/api/staff/summary", headers=staff_auth)
        check("summary 200", r.status_code == 200, r.text[:160])

        banner("admin")
        r = client.post("/api/auth/login", json={"identifier": "admin@scan2go.test", "password": PASSWORD})
        admin_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}

        r = client.get("/api/admin/overview", headers=admin_auth)
        check("overview 200", r.status_code == 200, r.text[:200])
        ov = r.json()
        check("2 orders recorded", ov["orders_total"] == 2, str(ov.get("orders_total")))
        check("revenue recorded", ov["revenue_month_paise"] > 0, str(ov.get("revenue_month_paise")))

        r = client.get("/api/admin/users", headers=admin_auth)
        check("users list 200", r.status_code == 200, r.text[:140])

        r = client.get("/api/admin/offers", headers=admin_auth)
        check("offers list 200", r.status_code == 200, r.text[:140])
        check("offers seeded", len(r.json()) >= 4, str(len(r.json())))

        r = client.get("/api/admin/reports/sales", headers=admin_auth)
        check("sales report 200", r.status_code == 200, r.text[:140])

        banner("role isolation")
        r = client.get("/api/admin/overview", headers=auth)
        check("customer blocked from admin", r.status_code == 403, r.text[:120])
        r = client.get("/api/staff/inventory", headers=auth)
        check("customer blocked from staff", r.status_code == 403, r.text[:120])
        r = client.get("/api/staff/inventory")
        check("anon blocked", r.status_code == 401, r.text[:120])

    banner("RESULT")
    if failures:
        print(f"{len(failures)} FAILURES:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())