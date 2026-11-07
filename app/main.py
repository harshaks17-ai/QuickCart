from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import settings
from app.core.errors import (
    AppError,
    app_error_handler,
    error_payload,
    unhandled_error_handler,
    validation_error_handler,
)
from app.db.base import Base
from app.db.session import engine
from app.services import verify_worker

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s :: %(message)s",
)
log = logging.getLogger("scan2go")

WEB_DIR = Path(__file__).resolve().parents[1] / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    if settings.seed_on_startup:
        from app.seed import seed_if_empty

        seed_if_empty()
    verify_worker.start_worker(app)
    log.info("Scan2Go ready on %s (%s)", settings.public_base_url, settings.environment)
    try:
        yield
    finally:
        await verify_worker.stop_worker(app)


app = FastAPI(
    title="Scan2Go API",
    version="1.0.0",
    description="Queue-free self-checkout: scan, pay, exit.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
app.add_exception_handler(Exception, unhandled_error_handler)

from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Branch-Id"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # SAMEORIGIN on top of CSP frame-ancestors as a belt for older browsers
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(), microphone=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "; ".join(
            (
                "default-src 'self'",
                # Google identity iframe loads accounts.google.com/gsi/client;
                # the Razorpay modal loads checkout.razorpay.com/v1/checkout.js
                "script-src 'self' https://accounts.google.com https://checkout.razorpay.com",
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                "font-src 'self' data: https://fonts.gstatic.com",
                "img-src 'self' data: blob: https:",
                "media-src 'self' blob:",
                "connect-src 'self' https://accounts.google.com https://api.razorpay.com https://lumberjack.razorpay.com",
                "frame-src 'self' https://accounts.google.com https://api.razorpay.com https://checkout.razorpay.com",
                "worker-src 'self' blob:",
                "object-src 'none'",
                "base-uri 'self'",
                "form-action 'self'",
                "frame-ancestors 'self'",
            )
        ),
    )
    if settings.environment == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    apply_static_cache_policy(request, response)
    return response


# The browser must never decide on its own how long a front-end asset is good
# for. Without an explicit Cache-Control, StaticFiles only sends Last-Modified
# and the browser invents a heuristic freshness lifetime from it, which is how a
# phone ends up pinned to a build that was deleted days ago.
ASSET_SUFFIXES = (".js", ".css", ".svg", ".png", ".jpg", ".webp", ".woff2", ".webmanifest", ".ico")


def apply_static_cache_policy(request: Request, response) -> None:
    path = request.url.path
    if path == "/sw.js":
        # The service worker is the one file that must always be re-fetched, or
        # an old worker keeps serving an old app forever.
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return
    if path.endswith(".html") or path == "/" or path.endswith(ASSET_SUFFIXES):
        # Always revalidate, but let a 304 keep the payload off the wire.
        response.headers.setdefault(
            "Cache-Control", "no-cache, must-revalidate, max-age=0"
        )


app.include_router(api_router)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    path = WEB_DIR / "icons" / "favicon.svg"
    if path.exists():
        return FileResponse(path, media_type="image/svg+xml")
    return JSONResponse(status_code=404, content=error_payload("not_found", "No favicon"))


if WEB_DIR.exists():
    # uploaded store logos live outside the code bundle; they get their own
    # mount so an operator can point assets at a volume later on
    app.mount("/logos", StaticFiles(directory=str(settings.logos_dir)), name="logos")
    # the brand logos shipped inside the web bundle get their own prefix, so
    # /logos/uploads can never shadow them (or vice versa)
    brand_logos = WEB_DIR / "logos"
    if brand_logos.exists():
        app.mount("/brand-logos", StaticFiles(directory=str(brand_logos)), name="brand-logos")
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")


def create_all() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_late_columns()


def _ensure_late_columns() -> None:
    """create_all never alters existing tables. Physical specs (weight,
    manufactured date) were added after the first release, so an upgraded
    deployment would 500 on every product read until the migration runs.
    Add the columns idempotently instead of forcing a DB wipe."""
    if not settings.is_sqlite:
        return
    from sqlalchemy import inspect, text

    wanted = {
        "products": [("weight_g", "INTEGER NOT NULL DEFAULT 0")],
        "branch_products": [("manufactured_date", "DATETIME")],
    }
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in wanted.items():
            if not inspector.has_table(table):
                continue
            have = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    create_all()
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=settings.debug)