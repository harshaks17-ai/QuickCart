from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from mongoengine import DateTimeField, Document, StringField


def utcnow() -> datetime:
    """Naive UTC timestamp (matches how we persist datetimes)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class EnumField(StringField):
    """Stores a str-enum as its plain value and hands back the enum member.

    Keeps `obj.status == OrderStatus.PAID`, `obj.status.value` and
    `obj.status is OrderStatus.PAID` all working, while only the plain
    string value is ever written to the database.
    """

    def __init__(self, enum_class: type[enum.Enum], **kwargs):
        self.enum_class = enum_class
        kwargs.setdefault("choices", [e.value for e in enum_class])  # type: ignore[arg-type]
        super().__init__(**kwargs)

    def to_mongo(self, value):  # type: ignore[no-untyped-def]
        if isinstance(value, enum.Enum):
            return value.value
        return value

    def to_python(self, value):  # type: ignore[no-untyped-def]
        if value is None or isinstance(value, self.enum_class):
            return value
        try:
            return self.enum_class(value)
        except (ValueError, KeyError):
            return value


class BaseDocument(Document):
    """Shared shape for every collection: UUID string id + timestamps.

    String UUIDs (not ObjectIds) keep every API id, JWT `sub` claim and
    order number exactly as they were before the migration.
    """

    id = StringField(primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at = DateTimeField(default=utcnow)
    updated_at = DateTimeField(default=utcnow)

    meta = {"abstract": True}

    def save(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.updated_at = utcnow()
        return super().save(*args, **kwargs)
