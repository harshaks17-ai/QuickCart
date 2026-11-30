from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import Field

from app.core.deps import CurrentUser, DbSession, admin_only
from app.models.user import Feedback, User
from app.schemas.common import CamelBase, ORMBase

router = APIRouter(prefix="/api", tags=["feedback"])


class FeedbackIn(CamelBase):
    category: str = Field(default="general", pattern="^(general|scanner|payment|store|bug|other)$")
    rating: int = Field(default=0, ge=0, le=5)
    message: str = Field(min_length=4, max_length=1200)
    context: str | None = Field(default=None, max_length=255)


class FeedbackOut(ORMBase):
    id: str
    category: str
    rating: int
    message: str
    context: str | None
    status: str
    created_at: datetime


class FeedbackAdminOut(FeedbackOut):
    """The admin console also sees who said it."""

    user_name: str = ""
    user_phone: str | None = None


@router.post("/feedback", response_model=FeedbackOut, status_code=201)
def send_feedback(payload: FeedbackIn, user: CurrentUser, db: DbSession):
    row = Feedback(
        user_id=user.id,
        category=payload.category,
        rating=payload.rating,
        message=payload.message.strip(),
        context=payload.context,
        status="new",
    )
    row.save()
    return FeedbackOut.model_validate(row)


@router.get("/feedback/mine", response_model=list[FeedbackOut])
def my_feedback(user: CurrentUser, db: DbSession):
    rows = Feedback.objects(user_id=user.id).order_by("-created_at").limit(25)
    return [FeedbackOut.model_validate(r) for r in rows]


@router.get("/admin/feedback", response_model=list[FeedbackAdminOut])
def all_feedback(
    db: DbSession,
    actor: CurrentUser,
    status: str | None = Query(default=None, pattern="^(new|seen|closed)$"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    admin_only(actor)
    qs = Feedback.objects
    if status:
        qs = qs.filter(status=status)
    rows = list(qs.order_by("-created_at").skip(offset).limit(limit))

    user_ids = [r.user_id for r in rows]
    users = {u.id: u for u in User.objects(id__in=user_ids)}
    out: list[FeedbackAdminOut] = []
    for row in rows:
        item = FeedbackAdminOut.model_validate(row)
        user = users.get(row.user_id)
        item.user_name = (user.full_name if user else "") or "Customer"
        item.user_phone = user.phone if user else None
        out.append(item)
    return out


@router.patch("/admin/feedback/{feedback_id}", response_model=FeedbackOut)
def update_feedback(
    feedback_id: str,
    payload: dict,
    db: DbSession,
    actor: CurrentUser,
):
    admin_only(actor)
    row = Feedback.objects(id=feedback_id).first()
    if row is None:
        from app.core.errors import NotFound

        raise NotFound("Feedback not found.", code="feedback_missing")
    new_status = str(payload.get("status", "")) if payload else ""
    if new_status not in ("new", "seen", "closed"):
        from app.core.errors import ValidationFailed

        raise ValidationFailed("Status must be new, seen or closed.")
    row.status = new_status
    row.save()
    return FeedbackOut.model_validate(row)
