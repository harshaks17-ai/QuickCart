# QuickCart — Project Briefing

**Queue-free self-checkout for Indian supermarkets**
Version 1.0.0 · FastAPI + PWA · MongoDB

---

## 1. In one paragraph

QuickCart lets a shopper scan the barcodes of the items in their trolley with their own
phone, pay by UPI, card or cash, receive a GST tax invoice with the supermarket's own
logo and a signed single-use exit QR, and walk out without standing in a billing queue.
The same system gives the supermarket a store console (stock, offers, sales), a separate
exit-gate desk that verifies the QR, a separate cash-counter desk that confirms cash
payments, and the network owner an admin console to create supermarkets, branches and
staff logins. It is a full-stack web application, installable as a PWA on Android and
iPhone, built entirely on real database data — no hard-coded demo catalogues.

---

## 2. Problem statement

In large-format Indian supermarkets, billing is the biggest friction point:

- Customers queue at a few manned counters even when they have 3–4 items.
- Cashiers key in every barcode, so errors and shrinkage are common.
- Paper bills are lost, and exit-gate staff cannot verify whether a trolley was paid for.
- Store owners have no live view of stock, offers or sales across branches.
- Cash payments are handled at the same counter, mixing verification with billing.

**QuickCart moves scanning and payment to the customer's phone**, and splits
post-purchase checks into dedicated desks (exit gate, cash counter) so each person has
one job and one login.

---

## 3. Users and consoles

| Surface | URL | Who uses it | What they do |
|---|---|---|---|
| Customer app (PWA) | `/` | Shopper | Pick city → store → scan → cart → pay → bill + exit QR |
| Sign up / sign in | `/signup.html`, `/login.html` | Shopper | Self-registration, phone/email + password |
| Store console | `/staff.html` | Branch staff | Inventory, restock, add products, offers, sales |
| Exit-gate desk | `/exit.html` | Gate staff | Scan the customer's exit QR, see itemised purchase, allow exit, scan history |
| Cash-counter desk | `/cash.html` | Cashier | Scan/type bill, see purchase + bill, confirm cash, mark PAID |
| Admin console | `/admin.html` | Network owner | Create supermarkets/branches/logins, logos, users, sales, feedback |
| Test barcode sheet | `/barcodes.html` | Anyone | Printable EAN-13 codes for camera testing |
| API docs | `/api/docs` | Developers | Swagger UI for every endpoint |

Five roles are enforced end-to-end: **customer, store, gate, cashier, admin**.
Each desk has its own login and its own API permissions: a gate login cannot
open the store console, a cashier cannot verify exits, and **store staff can
neither approve an exit nor close a cash order** — those are the gate desk's
and the cash desk's jobs alone. Store staff only ever see their own branch's
data.

---

## 4. End-to-end flow (the demo story)

1. **Sign up** as a customer (phone + email + password) — no admin approval needed.
2. **Choose location**: the city page always lists all Indian states/cities, even where
   no store exists yet, and ranks the customer's exact city first.
3. **Pick a supermarket branch**, e.g. DMart Gandhinagar.
4. **Scan a product barcode** with the phone camera (or type the code).
   The scan card shows product name, brand, barcode, weight, manufactured date,
   expiry date and price. A barcode can be added only **once** per basket; quantity is
   changed with + / − steppers, never by re-scanning.
5. **Cart** totals the whole basket, including **total product weight**, GST and any
   branch offer (e.g. "Dairy Morning Saver").
6. **Checkout**: choose UPI/card (simulated gateway, or real Razorpay test keys) or cash.
7. **Online payment** returns a bill immediately: a genuine **TAX INVOICE** PDF with the
   supermarket's own logo, branch address, GSTIN, HSN codes, CGST/SGST slabs, amount in
   words, bill barcode, and a signed **exit QR** valid for 180 seconds (the app
   renews it by itself if it lapses before the shopper reaches the gate).
8. **Cash payment**: the order goes to `cash_pending`; the customer gets a bill but no
   exit pass yet.
9. **Cash counter** (`/cash.html`): cashier scans the bill barcode (or types the bill /
   order number) → sees the purchase details and bill → customer pays cash → cashier taps
   **₹ PAID** → stock deducts, bill is marked paid, exit pass is issued.
10. **Exit gate** (`/exit.html`): gate staff scan the QR → sees an itemised verdict
    (approved / already used / expired / wrong branch / unpaid cash) with the
    full basket — order, bill, customer, payment mode and every line — plus the
    scan history. The first scan consumes the pass; a second scan is always
    rejected, and the refusal still carries the basket so the desk can see what
    the customer is carrying. The camera stops after a scan, so one pass is
    never reported twice.

---

## 5. Feature list

### Customer
- Installable PWA with splash animation, offline shell and new aperture-lens logo.
- City/state browsing with search; empty states that still list the full city catalogue.
- Camera barcode scanning (html5-qrcode) with torch-free, aligned viewfinder.
- Scan-once rule, quantity steppers, remove item, live GST and offer calculation.
- Product detail: name, brand, barcode, unit, weight, manufactured date, expiry date.
- Whole-basket weight total on cart and checkout.
- UPI / card / cash payment; order history; bill PDF download; exit QR with countdown.
- Profile, saved phone/email, feedback form.

### Store console
- Inventory for the staff member's own branch only: stock, price, weight, mfg/expiry.
- Restock by **scanning** the barcode (camera), not typing; quantity and dates captured.
- Add a new product to the branch catalogue; duplicate barcode in another store is
  rejected with `409 barcode_taken`, same-store re-add becomes a restock.
- Offers: percent, flat, buy-X-get-Y, combo; scoped to the branch's own supermarket.
  Global offers are read-only for store staff (admin-owned).
- Sales summary, top sellers, stock movements, low-stock list.
- **No exit-verification and no cash-counter option**: both desks have their own
  logins, so the store console shows neither the panel nor the permission.

### Admin console
- Network overview: every store, every branch, counts, sales.
- **New supermarket creator**: name, brand identity, logo upload (client-side downscale,
  2 MB server cap, magic-byte check), branches, and the first dashboard login.
- Add branch, add staff login with a role picker: store / exit gate / cash counter.
- User management (activate/deactivate), sales reports, feedback inbox, stock movements.
- Maintenance actions: payment verification sweep, stale-cart cleanup.
- Admin console deliberately has **no catalogue or offer UI** — those belong to stores.

### Exit gate and cash counter
- Separate pages, separate logins, role-guarded APIs — a store login cannot
  reach either desk.
- Gate: itemised verdict with the full basket (order, bill, customer, payment
  mode, every line and the total), scan history table, and a scan-next reset.
- Cash: lookup by bill number **or** order number, purchase detail, PAID confirmation,
  waiting-for-cash queue, post-confirm receipt card.
- PAID only appears after the bill is scanned/loaded, so the wrong bill cannot be closed
  by accident.

### Billing
- Real tax-invoice layout generated with ReportLab on every download (never stale).
- Supermarket's own uploaded logo (falls back to bundled brand art).
- HSN code per item, GST rate per item, CGST/SGST slab table, round-off, amount in words
  using the Indian numbering system (lakh/crore), bill barcode, thank-you line.
- Amounts stored as **integer paise** everywhere — no floating-point money.

---

## 6. Architecture

```
Phone / browser (PWA)
  HTML + CSS + vanilla JS, service worker, manifest, html5-qrcode
        │  HTTPS / JSON
        ▼
FastAPI application (single process)
  ├── /api/auth        signup, login, refresh, logout, OTP, OAuth
  ├── /api/shop        cities, stores, branches, products, cart, offers
  ├── /api/checkout    checkout, confirm, status, orders, bill.pdf, exit-qr.png
  ├── /api/staff       inventory, restock, offers, exit verify, cash lookup/confirm
  ├── /api/admin       stores, branches, staff, logos, users, reports, feedback
  ├── /api/webhooks    Razorpay capture events
  └── static mounts    / (PWA), /logos (uploads), /brand-logos (bundled art)
        │
        ▼
mongoengine ODM ── indexes created on startup ── MongoDB (local service / Atlas)
```

**Key design choices**

- One deployable service: the API also serves the PWA, so there is no CORS setup and no
  second hosting bill.
- Server is the only source of truth: price, offers, GST, discounts and totals are
  always recomputed on the server; the client cannot send a price.
- Stock is decremented only after payment is verified, inside one transaction, with a
  guarded `stock_qty >= qty` update so two shoppers cannot oversell the last unit.
- Money is integer paise; GST is integer half-up arithmetic with largest-remainder
  allocation for offer discounts, so totals never drift by a paisa.
- Exit passes are HMAC-signed, bound to one order + one branch, short-lived, and consumed
  by a single atomic update.
- The PWA uses a network-first shell with a versioned cache (`s2g-v10`), so a new deploy
  cannot leave a phone stuck on stale JavaScript.

---

## 7. Data model (main tables)

| Area | Tables |
|---|---|
| Identity | `users`, `refresh_tokens`, `otp_requests`, `oauth_identities`, `feedback` |
| Network | `stores`, `branches` |
| Catalogue | `products`, `branch_products`, `stock_movements` |
| Offers | `offers`, `offer_products` |
| Shopping | `carts`, `cart_items` |
| Orders & money | `orders`, `order_items`, `payments`, `bills`, `bill_counters`, `checkout_holds` |
| Exit control | `exit_tokens` |
| Operations | `audit_logs`, `app_settings`, `webhook_events` |

Products are global; each branch has its own `branch_products` row for price, stock,
weight and batch dates. That is how one barcode is one product, but each store controls
its own price and stock.

---

## 8. Security

- **Argon2id** password hashing; passwords never logged or returned.
- **JWT access + refresh** tokens; refresh tokens rotate on use and are revocable;
  deactivated accounts cannot refresh.
- **Login lockout** after repeated failures + **rate limiting** (10/min/IP) on signup,
  login, refresh and OTP.
- **Role guards on every endpoint** — `admin_only`, `store_staff`, `gate_staff`,
  `cashier_staff` — with branch scoping so staff never read another branch's data.
  The gate and cash guards admit **only** their own role: a store account
  cannot approve an exit or close a cash order.
- **Payment signatures** verified server-side with constant-time compare; confirmation
  is idempotent, so replayed callbacks cannot double-decrement stock.
- **Exit passes** signed, single-use, branch-bound, 180-second TTL. A refused
  scan still returns the basket it belonged to, so the gate can see what the
  customer is carrying. A used pass can never be renewed — the same basket
  cannot leave the store twice.
- The customer's app **renews an expired pass by itself** and re-renders the QR,
  so a shopper walking to the gate never holds a dead code.
- **Webhooks** signature-checked and de-duplicated by event id.
- Logo uploads: size cap, magic-byte sniff, generated filename, served from a dedicated
  static mount.
- Strict CORS allow-list, `X-Content-Type-Options`, `Referrer-Policy`, restricted
  `Permissions-Policy` (camera allowed only on this origin), HSTS in production.
- Consistent error envelope: `{"error": {"code": "...", "message": "..."}}`, with
  human-readable validation messages.
- No secrets in code; `.env` git-ignored, `.env.example` is the template.

---

## 9. Payments

- Default is a **simulated test gateway**: the browser computes an HMAC-SHA256 signature
  over `order_id|payment_id` the same way Razorpay does, and the server verifies it.
  No keys, no network, no real money — ideal for a college demo.
- Real **Razorpay TEST** keys can be enabled with four environment variables; the app then
  loads Razorpay Checkout. Live keys are explicitly out of scope.
- Three independent verification layers prevent lost payments:
  1. client posts the signed result immediately;
  2. a background worker polls pending payments every 20 s and expires them after a cap;
  3. the Razorpay webhook confirms captures, ignoring duplicates.
- Cash is a first-class path: order `cash_pending` → cashier confirms → paid + exit pass.

---

## 10. Testing and verification

- **55 pytest tests** — pricing/offers/GST engine, auth and rate limits, cart maths,
  payments and signatures, idempotency, single-use exit pass, cash confirmation, stock
  movements, PDF generation, role isolation (including gate/cash/store separation),
  admin API.
- **End-to-end smoke script** (`tests/smoke_e2e.py`) against a live server.
- **Headless browser checks** (Puppeteer + jsdom): DOM smoke, login failures, camera
  alignment, navigation/back-stack, persistence, MVP flows, split-desk checks.
- **Desk checks** (`tests/desk_checks.js`) drive the real exit desk and store console
  in Chromium: the scanned basket is shown, a repeat scan never wipes it, and each
  desk refuses the other role's account.
- **Ad-hoc verification scripts** used during development: spec compliance, bill PDF
  content parsing, split-desk permissions, barcode cross-store conflict, amount in words.
- Manual phone testing for camera alignment, PWA install, splash and offline shell.
- Latest known status: **55/55 pytest pass**, all browser suites pass, bill PDF parsed
  and verified, gate/cashier/store role separation verified.

---

## 11. How to run and demo

On the demo machine:

```powershell
cd H:\QuickCart
.\run.bat
```

Open `http://localhost:8000`. First run creates the virtualenv, writes `.env`, and
seeds the administrator only. For the full demo world:

```powershell
.\.venv\Scripts\python.exe -m app.seed --demo
```

**Demo logins (password `scan2go123` for all seeded accounts)**

| Role | Phone | Email | Page |
|---|---|---|---|
| Admin | `9000000001` | `admin@scan2go.test` | `/admin.html` |
| Store staff (DMart Gandhinagar) | `9000000002` | `store@scan2go.test` | `/staff.html` |
| Customer (Priya Sharma) | `9000000003` | `customer@scan2go.test` | `/` |
| Exit-gate desk | `9000000005` | — | `/exit.html` |
| Cash-counter desk | `9000000006` | — | `/cash.html` |

Production behaviour is **admin-only seed**: the live database starts with one admin
login and no stores. Supermarkets are created from the admin console, staff logins are
issued per branch, and customers self-register.

**Current development database**: 12 supermarkets, 96 branches, 290 products,
2,016 branch price/stock rows, 36 offers, 15 completed orders/bills, 6 users.

---

## 12. Deployment

The app is deploy-ready as a single service:

- **Database**: MongoDB Atlas free tier (a local MongoDB service for demos).
- **App**: Render free web service; build `pip install -r requirements.txt`, start
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`.
- Run `python -m app.seed` once in the host shell (collections and indexes are
  created automatically at startup).
- Environment variables: `ENVIRONMENT`, `SECRET_KEY`, `MONGODB_URI`, `MONGODB_DB`,
  token lifetimes, CORS origins, Razorpay keys (optional).
- For a quick classroom demo the same server can be exposed through a Cloudflare quick
  tunnel (`cloudflared tunnel --url http://127.0.0.1:8000`), which yields a temporary
  public HTTPS URL — convenient for showing the PWA on a real phone.

---

## 13. Scope boundaries and future work

**In scope now**

- Real-data-only customer, store, admin, exit-gate and cash-counter surfaces.
- Barcode scan-once, weight/date capture, GST invoice with store logo, signed exit QR.
- Role separation across five roles, branch-scoped data, full audit trail.
- Automated tests and browser verification.

**Not yet built / queued**

- Production SMS + Gmail OTP delivery (OTP endpoints already exist in dev mode).
- Real payment gateway go-live (test gateway is intentional for the demo).
- Multi-currency, returns/refunds workflow, loyalty points, printer integration.
- Native mobile apps (the PWA covers install on Android/iPhone).

---

## 14. One-slide summary for the coordinator

> **QuickCart** is a self-checkout PWA for Indian supermarkets. A customer scans their
> own basket, pays by UPI/card/cash, and receives a GST invoice with a single-use exit QR.
> Store staff manage inventory and offers, a gate desk verifies the QR, a cash desk
> confirms cash, and an admin console creates the entire supermarket network. Built with
> FastAPI, mongoengine, MongoDB and a vanilla-JS PWA; 55 automated tests cover
> pricing, payments, stock, roles and billing. The project demonstrates secure full-stack
> design, real tax-invoice generation, role-based access control, and an end-to-end retail
> workflow on live data.
