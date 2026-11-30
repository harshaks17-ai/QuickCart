"""Test fixtures. Environment is configured before the app is imported."""

from __future__ import annotations

import os

import pytest

os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "pytest-secret-key-0123456789-abcdefghijklmnop"
os.environ["MONGODB_DB"] = "quickcart_test"
os.environ["SEED_ON_STARTUP"] = "false"
os.environ["RAZORPAY_KEY_ID"] = ""
os.environ["RAZORPAY_KEY_SECRET"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.db.session import connect_db, disconnect_db, ensure_indexes  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

TEST_DB = "quickcart_test"
PASSWORD = "scan2go123"
BARCODES = ["8901234567890", "8901725100087", "8901063093116", "8901491109871", "8901491101815"]


@pytest.fixture(scope="session", autouse=True)
def prepared_db():
    # first connect wins: the whole suite runs against quickcart_test only
    db = connect_db(TEST_DB)
    db.client.drop_database(TEST_DB)  # leftovers from an earlier run
    ensure_indexes()
    # the app ships with an empty catalogue; the suite needs barcodes
    seed(db, with_products=True)
    yield
    # every TestClient lifespan shut the client down — reopen to clean up
    fresh = connect_db(TEST_DB)
    fresh.client.drop_database(TEST_DB)
    disconnect_db()


@pytest.fixture()
def client(prepared_db):
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clear_rate_limits():
    from app.api.routers import auth as auth_router

    auth_router._limiter.reset_all()
    auth_router._login_guard.reset_all()
    auth_router._otp_guard.reset_all()
    yield
    auth_router._limiter.reset_all()


def auth_for(client: TestClient, identifier: str) -> dict:
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": "Bearer " + res.json()["access_token"]}


@pytest.fixture()
def customer(client):
    return auth_for(client, "customer@scan2go.test")


@pytest.fixture()
def staff(client):
    return auth_for(client, "store@scan2go.test")


@pytest.fixture()
def gate(client):
    """Exit-gate desk login: its own account, its own branch."""
    return auth_for(client, "9000000005")


@pytest.fixture()
def cashier(client):
    """Cash-counter desk login: its own account, its own branch."""
    return auth_for(client, "9000000006")


@pytest.fixture()
def admin(client):
    return auth_for(client, "admin@scan2go.test")


@pytest.fixture()
def branch_id(client) -> str:
    stores = client.get("/api/stores").json()
    return stores[0]["branches"][0]["id"]


@pytest.fixture()
def branch(client, staff) -> dict:
    """The branch the seeded store staff belongs to, so staff and customer agree."""
    me = client.get("/api/auth/me", headers=staff).json()
    branch_id = me.get("branch_id")
    stores = client.get("/api/stores").json()
    found = None
    for store in stores:
        for b in store["branches"]:
            if b["id"] == branch_id:
                found = (store, b)
    store, b = found or (stores[0], stores[0]["branches"][0])
    return {"store": store, "branch": b, "id": b["id"]}


@pytest.fixture()
def sample_barcodes(client, branch, customer) -> list[str]:
    """Barcodes that actually exist at this branch, straight from the catalogue."""
    found = client.get(f"/api/products/search?branch_id={branch['id']}&q=&limit=6", headers=customer).json()
    return [item["barcode"] for item in found.get("items", [])]


@pytest.fixture()
def cart(client, customer, branch):
    res = client.post("/api/cart/select-branch", json={"branch_id": branch["id"]}, headers=customer)
    assert res.status_code == 200, res.text
    return res.json()["cart_id"]