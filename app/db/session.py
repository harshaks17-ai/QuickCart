from __future__ import annotations

from collections.abc import Iterator

import mongoengine
from pymongo.database import Database

from app.core.config import settings

_connected = False
_active_name: str | None = None


def connect_db(db_name: str | None = None) -> Database:
    """Open the MongoDB connection (idempotent) and return the Database handle.

    The FIRST call decides the database name — later calls (and the FastAPI
    dependency) reuse it, so a test suite can connect to `quickcart_test`
    before the app ever touches the real `quickcart` database.
    """
    global _connected, _active_name
    if _connected and _active_name:
        return mongoengine.get_connection()[_active_name]
    # the first call decides for the whole process — even across a
    # disconnect/reconnect cycle (TestClient lifespans close the client)
    name = db_name or _active_name or settings.mongodb_db
    mongoengine.connect(
        db=name,
        host=settings.mongodb_uri,
        alias="default",
        uuidRepresentation="standard",
    )
    _connected = True
    _active_name = name
    return mongoengine.get_connection()[name]


def active_db_name() -> str:
    """Name of the database the connection is currently attached to."""
    return _active_name or settings.mongodb_db


def disconnect_db() -> None:
    global _connected
    if _connected:
        mongoengine.disconnect(alias="default")
        _connected = False
    # _active_name is deliberately kept: the database decision is process-wide


def ensure_indexes() -> None:
    """Create every collection index defined in the models."""
    from mongoengine.base.common import _document_registry

    from app import models  # noqa: F401  (import registers all Document classes)

    # embedded documents share the registry but have no collection/indexes,
    # and abstract bases (BaseDocument) never materialise either
    for cls in list(_document_registry.values()):
        if issubclass(cls, mongoengine.Document) and not cls._meta.get("abstract"):
            cls.ensure_indexes()


def get_db() -> Iterator[Database]:
    """FastAPI dependency: the raw pymongo Database (for aggregations)."""
    yield connect_db()


def ping_db() -> bool:
    """Cheap health probe: is mongod answering?"""
    try:
        connect_db().client.admin.command("ping")
        return True
    except Exception:  # noqa: BLE001 - health endpoint swallows everything
        return False
