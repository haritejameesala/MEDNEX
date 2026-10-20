"""
Database engine and session management.

Sets up the async SQLAlchemy 2.0 engine and a session factory. This module
deliberately contains no ORM models (see app/database/base.py for the
Declarative Base those models will inherit from, starting Phase 1) — its
only job is connection management.

Usage (from Phase 1 onward, in a FastAPI route dependency):

    from app.core.database import get_db

    @router.get("/patients")
    async def list_patients(db: AsyncSession = Depends(get_db)):
        ...
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool, StaticPool

from app.config import settings
from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
import app.models  # noqa: F401

logger = logging.getLogger(__name__)


def _is_sqlite_url(url: str) -> bool:
    return url.startswith("sqlite")


def create_engine(url: str | None = None) -> AsyncEngine:
    """Build an async engine with SQLite-safe pooling when needed."""
    database_url = url or settings.database_url
    kwargs: dict = {
        "echo": settings.app_debug,
        "future": True,
    }
    if _is_sqlite_url(database_url):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in database_url:
            kwargs["poolclass"] = StaticPool
        else:
            kwargs["poolclass"] = NullPool
    return create_async_engine(database_url, **kwargs)


def _enable_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------
# SQLite uses NullPool (file) or StaticPool (in-memory). WAL + FK pragmas
# are applied on connect below.
engine: AsyncEngine = create_engine()

if _is_sqlite_url(str(engine.url)):
    event.listen(engine.sync_engine, "connect", _enable_sqlite_pragmas)

# Ensure the declarative base is imported at startup so future ORM models
# register themselves with SQLAlchemy metadata when the app boots.
_ = Base

# --------------------------------------------------------------------------
# Session factory
# --------------------------------------------------------------------------
# `expire_on_commit=False` so ORM objects remain usable (e.g. for response
# serialization) after the transaction that fetched them has committed.
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields a database session per request and
    guarantees it's closed afterward, committing on success and rolling
    back on any unhandled exception.

    This is intentionally generic: Phase 1 route handlers can depend on it
    without needing to manage session lifecycle themselves.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def db_session_context() -> AsyncGenerator[AsyncSession, None]:
    """
    Context-manager variant of `get_db`, for use outside FastAPI's DI
    system — e.g. inside Celery tasks (Phase 2 onward), which have no
    request/response cycle to hang a dependency off of.

    Usage:
        async with db_session_context() as db:
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Create database tables for all imported models when startup initializes the app."""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(ensure_visit_intake_columns)
        logger.info("Database schema initialized")
    except Exception:
        logger.exception("Database schema initialization failed")
        raise


async def check_database_connection() -> bool:
    """
    Lightweight connectivity check used by the health endpoint and by
    startup logging. Returns True if a trivial query succeeds.
    """
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database connectivity check failed")
        return False
