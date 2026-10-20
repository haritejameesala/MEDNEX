"""Database package — the ORM Declarative Base.

Distinct from app/core/database.py: that module manages the *connection*
(engine, sessions); this package holds the *Base* class that ORM models
(added in app/models/ starting Phase 1) will inherit from.
"""

from app.database.base import Base
from app.database.types import GUID, PortableJSON

__all__ = ["Base", "GUID", "PortableJSON"]
