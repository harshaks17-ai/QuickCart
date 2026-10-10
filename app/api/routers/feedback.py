from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession, admin_only, admin_only
from app.models.user import Feedback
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
    db.add(row)
    db.commit()
    db.refresh(row)
    return FeedbackOut.model_validate(row)


@router.get("/feedback/mine", response_model=list[FeedbackOut])
def my_feedback(user: CurrentUser, db: DbSession):
    rows = db.scalars(
        select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.created_at.desc()).limit(25)
    ).all()
    return [FeedbackOut.model_validate(r) for r in rows]


@router.get("/admin/feedback", response_model=list[FeedbackOut])
def all_feedback(
    db: DbSession,
    actor: CurrentUser,
    status: str | None = Query(default=None, pattern="^(new|seen|closed)$"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    admin_only(actor)
    stmt = select(Feedback).order_by(Feedback.created_at.desc())
    if status:
        stmt = stmt.where(Feedback.status == status)
    rows = db.scalars(stmt.limit(limit).offset(offset)).all()
    return [FeedbackOut.model_validate(r) for r in rows]


@router.patch("/admin/feedback/{feedback_id}", response_model=FeedbackOut)
def update_feedback(
    feedback_id: str,
    payload: dict,
    db: DbSession,
    actor: CurrentUser,
):
    admin_only(actor)
    row = db.get(Feedback, feedback_id)
    if row is None:
        from app.core.errors import NotFound

        raise NotFound("Feedback not found.", code="feedback_missing")
    new_status = str(payload.get("status", "")) if payload else ""
    if new_status not in ("new", "seen", "closed"):
        from app.core.errors import ValidationFailed

        raise ValidationFailed("Status must be new, seen or closed.")
    row.status = new_status
    db.commit()
    db.refresh(row)
    return FeedbackOut.model_validate(row)