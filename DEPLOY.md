# Deploy Scan2Go for free

Everything below stays inside free tiers. Two services are needed: a Postgres
database and the app. The app serves the API *and* the PWA, so there is no second
service and no CORS setup.

> Free-tier caveat: Render free web services spin down after 15 minutes of inactivity
> and the first request after that takes **30 to 60 seconds** while the container wakes.
> Add the free uptime pings in section 6 to avoid a cold start on your own test runs.

---

## 1. Database - Neon (free Postgres)

1. Sign up at <https://neon.tech>, create a project named `scan2go`.
2. **Connect** -> copy the pooled connection string. It looks like:
   `postgresql://user:password@ep-xxx-pooler.region.aws.neon.tech/scan2go?sslmode=require`
3. Install the driver once:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install "psycopg[binary]"
   ```

4. Put this in the Render environment variables (section 4):

   ```
   DATABASE_URL=postgresql+psycopg://user:password@ep-xxx-pooler.region.aws.neon.tech/scan2go?sslmode=require
   ```

   The `postgresql+psycopg://` prefix tells SQLAlchemy which driver to use. Everything
   else in the app is unchanged.

Supabase works identically - use `postgresql+psycopg://postgres:<password>@db.<ref>.supabase.co:5432/postgres?sslmode=require`.

---

## 2. Deploy the app - Render (free web service)

1. Push this folder to a GitHub repository.
2. In Render: **New -> Web Service -> Connect repo**.
3. Fill in:

   | Field | Value |
   |---|---|
   | Environment | Python |
   | Build command | `pip install -r requirements.txt` |
   | Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
   | Health check path | `/health` |

4. Add the environment variables from section 4, then **Create Web Service**.
5. When the first build finishes you get a URL like `https://scan2go.onrender.com`.
6. Open `/api/version` once. If you get a JSON version, the API is up.

Postgres is the only thing that survives restarts. Because the seed data lives in
Postgres, deploys keep your catalogue.

---

## 3. Run migrations on the hosted database

After the first deploy, open the Render **Shell** tab and run:

```bash
alembic upgrade head
python -m app.seed
```

`app.seed` only inserts when the catalogue is empty, so it is safe to re-run.

---

## 4. Environment variables for Render

```
ENVIRONMENT=production
DEBUG=false
SECRET_KEY=<64 random characters>          <- python -c "import secrets;print(secrets.token_urlsafe(48))"
DATABASE_URL=postgresql+psycopg://...      <- from Neon
ACCESS_TOKEN_MINUTES=30
REFRESH_TOKEN_DAYS=30
CORS_ORIGINS=https://scan2go.onrender.com
PUBLIC_BASE_URL=https://scan2go.onrender.com
EXIT_TOKEN_TTL_SECONDS=180
PAYMENT_VERIFY_INTERVAL_SECONDS=20
RATE_LIMIT_AUTH_PER_MINUTE=10
SEED_ON_STARTUP=true

# Razorpay TEST keys (leave empty to use the built-in test gateway)
RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
RAZORPAY_WEBHOOK_SECRET=
PAYMENT_GATEWAY=simulated
```

Set `CORS_ORIGINS` to the exact public URL. The API and the PWA are served from the
same origin, so CORS is only needed if you host the frontend elsewhere.

---

## 5. Install it on your phone from the deployed URL

Android Chrome: open the URL -> menu -> **Add to Home screen** -> **Install**.
iPhone Safari: open the URL -> Share -> **Add to Home Screen**.

After installing, the app opens standalone with the custom icon and works from the
service worker cache. Camera scanning needs a secure origin - both `https://*.onrender.com`
and `localhost` qualify, so it works as soon as it is deployed.

---

## 6. Keep it awake (optional, free)

Render's free tier sleeps after 15 minutes idle. Two free options:

- **UptimeRobot** (free, 5 minute checks): add a monitor on
  `https://scan2go.onrender.com/health`. Every 5 minutes is enough to stay awake on
  the free tier.
- **cron-job.org**: hit the same URL every 10 minutes.

---

## 7. Optional free alternatives to Render

| Platform | Notes |
|---|---|
| **Railway** | free trial credit, `railway up` after `railway init` |
| **Fly.io** | free allowance, needs a credit card at signup |
| **PythonAnywhere** | free tier, manual WSGI file, no auto-deploy |
| **Cloudflare Pages + D1** | static only, needs a separate API host |

Render is the shortest path: one service, one free database, no Docker.

---

## 8. Razorpay webhooks on the deployed app

Dashboard -> Settings -> Webhooks -> add:

```
https://scan2go.onrender.com/api/webhooks/razorpay
Event: payment.captured
Secret: (paste the same value as RAZORPAY_WEBHOOK_SECRET)
```

Webhook deliveries are verified with the signing secret and de-duplicated by event id,
so retries are harmless.

---

## 9. Local phone testing without deploying

The camera only works on HTTPS or `localhost`, so on a real phone you need a tunnel.

```powershell
# Cloudflare (free, no account needed to start)
winget install Cloudflare.cloudflared
cloudflared tunnel --url http://localhost:8000
```

It prints a `https://something.trycloudflare.com` URL. Open it on the phone, sign in,
and scan. Keep your laptop on the same Wi-Fi, and re-run the tunnel whenever you restart
the server.

Alternatively install `ngrok` and run `ngrok http 8000`.

---

## 10. Post-deploy checklist

- [ ] `GET /health` returns `{"status":"ok","database":"up"}`
- [ ] `alembic upgrade head` ran without errors
- [ ] `/` loads the customer app and the service worker registers
- [ ] Sign in with the seeded customer, add items, complete a test payment
- [ ] Bill PDF downloads, exit QR scans once in `/staff.html`, second scan is rejected
- [ ] Stock drops in the store console after payment
- [ ] `/admin.html` shows the order and the revenue
- [ ] `SECRET_KEY` is not the default and `.env` was never committed