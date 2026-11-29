# QuickCart

Queue-free self-checkout for large single-operator retail chains. The customer scans
their own basket on the phone, pays by UPI, card or cash, gets a digital bill with a
signed single-use exit pass, and walks out. No paper, no queue.

A light, high-contrast interface with its own aperture-lens logo, installable as a PWA on
Android and iPhone.

---

## 1. What you get

| Surface | URL | Who signs in |
|---|---|---|
| Customer app (PWA) | `/` | Customer |
| Store console | `/staff.html` | Branch staff |
| Admin console | `/admin.html` | Admin |
| Printable test barcodes | `/barcodes.html` | anyone |
| API docs | `/api/docs` | anyone |

Demo accounts (created by the seed, password `scan2go123`):

```
customer@scan2go.test   customer   (also 9000000003)
store@scan2go.test      store staff, bound to Scan2Go Central
admin@scan2go.test      admin
```

---

## 2. Run it on your computer

```powershell
cd H:\scan2go
.\run.bat
```

That single command creates the virtualenv on first run, writes `.env` with a random
`SECRET_KEY`, applies Alembic migrations, seeds demo data, and starts the server.

Open <http://localhost:8000>.

Prefer to do it by hand:

```powershell
cd H:\scan2go
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\init_env.py
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The last seed command creates only the administrator login (admin-only, production-like). To load the full demo world (12 supermarket brands, 96 branches, products, offers and the `customer@scan2go.test` / `store@scan2go.test` / `admin@scan2go.test` accounts, all password `scan2go123`) for trying the app locally, run instead:

```powershell
.\.venv\Scripts\python.exe -m app.seed --demo
```

Useful extras:

```powershell
.\.venv\Scripts\python.exe -m pytest -q                 # full test suite
.\test_all.bat                                          # pytest + smoke + DOM checks
.\.venv\Scripts\python.exe scripts\make_barcode_sheet.py # regenerate /barcodes.html
.\.venv\Scripts\python.exe scripts\make_icons.py         # regenerate PWA icons
```

---

## 3. Try the whole flow locally

1. Sign in as `customer@scan2go.test` / `scan2go123`.
2. Pick **Scan2Go Central**.
3. Scan a barcode. No printer? Tap **Type code** and enter `8901234567890`, or open
   `/barcodes.html` on a second device and point the camera at the sheet.
4. Add four more items, change quantities, remove one - the totals, GST breakup and
   offers all come from the server.
5. Checkout, choose **UPI or card**, pay. With no Razorpay keys configured the built-in
   test gateway is used and a signed reference is generated in the browser exactly the
   way Razorpay does it, then verified on the server.
6. The bill screen shows the bill number, the GST breakup and the exit pass QR with a
   live countdown.
7. Open `/staff.html`, sign in as `store@scan2go.test`, scan that QR in
   **Exit verification**. The first scan approves the exit, the second is rejected.
8. Watch **Inventory**: stock dropped by the quantity you bought, and the product shows
   under units sold. Do a cash order and confirm it from **Cash counter**.

---

## 4. Project layout

```
app/
  api/routers/     auth, shop, checkout, staff, admin, webhooks, health
  core/            config, security (argon2 + JWT), errors, deps, rate limiting
  db/              SQLAlchemy base + session (SQLite tuned, Postgres compatible)
  models/          users, stores, branches, products, offers, carts, orders, bills,
                   payments, exit_tokens, stock_movements, audit, webhook_events
  services/        pricing (offers + GST), cart, checkout, payments, billing, exits,
                   verify_worker (background payment verification)
  seed.py          8 supermarket brands, 25 branches, 184 EAN-13 products, 17 offers
web/               PWA: index/staff/admin html, css, js, icons, vendor, sw, manifest
alembic/           migrations
scripts/           init_env, make_icons, make_barcode_sheet
tests/             pytest suite, end-to-end script, headless DOM smoke test
```

Money is stored as **integer paise** everywhere. Nothing is trusted from the client:
price, offers, GST and totals are always recomputed on the server.

---

## 5. Security in place

- Passwords hashed with **argon2id**; never logged, never returned.
- **JWT access + refresh** tokens. Refresh tokens rotate on use and are revocable;
  a deactivated account cannot refresh.
- **Role guards on every endpoint**: customer, store staff (scoped to one branch) and
  admin. Staff endpoints never read another branch's data.
- **Rate limiting** on signup, login and refresh (10 attempts/minute/IP).
- **Payment signature verified server side** with a constant-time compare, plus a
  server-to-server check with the gateway. Confirmation is idempotent, so a replayed
  callback can never double-decrement stock.
- **Stock decrements only after payment is verified**, inside one transaction, with a
  `stock_qty >= qty` guarded update so two shoppers cannot oversell the last unit.
- **Exit passes**: HMAC-signed, short-lived, bound to one order and one branch, and
  consumed with a single atomic update - a second scan is always rejected.
- **Webhooks** are signature-checked and de-duplicated by event id.
- Strict CORS allow-list, `X-Content-Type-Options`, `Referrer-Policy`, restricted
  `Permissions-Policy` (camera only on this origin), HSTS in production.
- No secrets in code. `.env` is git-ignored, `.env.example` is the template.
- Consistent error shape everywhere: `{"error": {"code": "...", "message": "..."}}`.

---

## 6. Payments

Works out of the box with the built-in **simulated test gateway** (no keys, no network,
no real money): the browser computes an HMAC-SHA256 signature over
`order_id|payment_id`, exactly like Razorpay's checkout does, and the server verifies it.

To use real Razorpay **TEST** keys, set these in `.env`:

```
RAZORPAY_KEY_ID=rzp_test_xxxxxxxx
RAZORPAY_KEY_SECRET=xxxxxxxx
RAZORPAY_WEBHOOK_SECRET=xxxxxxxx
PAYMENT_GATEWAY=razorpay
```

Restart and the app loads Razorpay Checkout instead. Never use live keys in this
project.

**Background verification** runs in three independent layers so a payment is never lost
if the customer's phone dies mid-checkout:

1. the client posts the signed result straight after checkout,
2. `app/services/verify_worker.py` polls the gateway every 20 s and confirms anything
   still pending (and expires it after `PAYMENT_VERIFY_MAX_ATTEMPTS`),
3. the Razorpay webhook (`/api/webhooks/razorpay`) confirms captures, ignoring
   duplicates by event id.

Point the webhook at `https://your-host/api/webhooks/razorpay`, subscribe to
`payment.captured`, and paste the signing secret into `RAZORPAY_WEBHOOK_SECRET`.

Razorpay test cards that always succeed: `4111 1111 1111 1111`, any future expiry, any CVV.
Test UPI: `success@razorpay`.

---

## 7. Database

SQLite by default (`scan2go.db`, WAL mode, foreign keys on). Nothing in the code is
SQLite specific: point `DATABASE_URL` at Postgres and the same migrations run.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head     # apply
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "change"
```

---

## 8. Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

51 tests: the offers and GST engine (stacking, caps, combos breaking when an item is
removed, rounding), auth and rate limiting, cart maths, the payment and signature
path, idempotency, the single-use exit pass, cash confirmation, stock movement, PDFs,
role isolation, and the admin API.