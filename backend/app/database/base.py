"""
Declarative Base for all SQLAlchemy ORM models.

No models are defined in Phase 0 (see AI_ROADMAP.md Phase 1 for `users`,
`patients`, etc.). This module exists now so that:
  1. Alembic's `env.py` has a stable `Base.metadata` to import and target
     for autogenerate, from the very first migration onward.
  2. Every future model file (app/models/user.py, app/models/patient.py, ...)
     has a single, consistent base to inherit from.

Uses SQLAlchemy 2.0's `DeclarativeBase` style rather than the legacy
`declarative_base()` factory function.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """
    Shared declarative base class.

    All ORM models across the app (app/models/*.py) inherit from this,
    e.g.:

        class User(Base):
            __tablename__ = "users"
            id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
            ...
    """

    pass
