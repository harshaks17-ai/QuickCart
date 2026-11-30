from __future__ import annotations

from datetime import datetime

from mongoengine import (
    BooleanField,
    DateTimeField,
    IntField,
    ListField,
    StringField,
)

from app.db.base import BaseDocument, EnumField, utcnow
from app.models.enums import UserRole


class User(BaseDocument):
    meta = {
        "collection": "users",
        "indexes": [
            "role",
            "branch_id",
            {"fields": ["email"], "unique": True, "sparse": True},
            {"fields": ["phone"], "unique": True, "sparse": True},
        ],
    }

    role = EnumField(UserRole, required=True)
    email = StringField(max_length=255)
    phone = StringField(max_length=20)
    password_hash = StringField(required=True)
    full_name = StringField(max_length=120, default="")
    is_active = BooleanField(default=True)
    last_login_at = DateTimeField()
    branch_id = StringField(max_length=36)


class RefreshToken(BaseDocument):
    meta = {
        "collection": "refresh_tokens",
        "indexes": [
            {"fields": ["jti"], "unique": True},
            "user_id",
            "expires_at",
        ],
    }

    user_id = StringField(required=True, max_length=36)
    jti = StringField(required=True, max_length=64)
    expires_at = DateTimeField(required=True)
    revoked_at = DateTimeField()
    user_agent = StringField(max_length=255)
    created_at = DateTimeField(default=utcnow)


class OtpRequest(BaseDocument):
    """One-time password for phone sign-in. Only the hash is stored."""

    meta = {
        "collection": "otp_requests",
        "indexes": ["phone", "-created_at"],
    }

    phone = StringField(required=True, max_length=20)
    code_hash = StringField(required=True, max_length=64)
    purpose = StringField(max_length=24, default="login")
    attempts = IntField(default=0)
    consumed_at = DateTimeField()
    expires_at = DateTimeField(required=True)
    created_at = DateTimeField(default=utcnow)


class OAuthIdentity(BaseDocument):
    """Links a Google or Apple identity to a user account."""

    meta = {
        "collection": "oauth_identities",
        "indexes": [
            {"fields": ["provider", "subject"], "unique": True},
            "user_id",
        ],
    }

    provider = StringField(required=True, max_length=16)
    subject = StringField(required=True, max_length=191)
    user_id = StringField(required=True, max_length=36)
    email = StringField(max_length=255)
    display_name = StringField(max_length=120)
    created_at = DateTimeField(default=utcnow)


class Feedback(BaseDocument):
    """Customer feedback, stored and visible to the admin console."""

    meta = {
        "collection": "feedback",
        "indexes": ["user_id", "-created_at"],
    }

    user_id = StringField(required=True, max_length=36)
    category = StringField(max_length=32, default="general")
    rating = IntField(default=0)
    message = StringField(required=True)
    context = StringField(max_length=255)
    status = StringField(max_length=24, default="new")
    created_at = DateTimeField(default=utcnow)
