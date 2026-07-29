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

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import text

from app.config import settings
from app.database import Base
import app.models  # noqa: F401

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------
# `pool_pre_ping` avoids handing out stale connections after Postgres
# restarts or idle timeouts (common in containerized environments).
engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=settings.app_debug,
    pool_pre_ping=True,
    future=True,
)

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
