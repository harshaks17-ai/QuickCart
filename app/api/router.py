from __future__ import annotations

from fastapi import APIRouter

from app.api.routers import admin, auth, checkout, feedback, health, shop, staff, webhooks

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(shop.router)
api_router.include_router(feedback.router)
api_router.include_router(checkout.router)
api_router.include_router(staff.router)
api_router.include_router(admin.router)
api_router.include_router(webhooks.router)

__all__ = ["api_router"]