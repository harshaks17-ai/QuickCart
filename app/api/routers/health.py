from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine
from app.version import __version__

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    started = datetime.now(timezone.utc)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "service": settings.app_name,
        "version": __version__,
        "database": "up" if db_ok else "down",
        "gateway": "razorpay" if settings.razorpay_enabled else "simulated-test",
        "time": started.isoformat(),
    }


@router.get("/api/version")
def version() -> dict:
    return {"version": __version__, "env": settings.environment}