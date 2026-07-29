"""
File storage interface (STUB — not a full implementation).

Phase 0 scope note: actual file upload/retrieval is API-layer behavior
(`POST /api/v1/documents/upload`, per AI_ROADMAP.md Phase 1), which is out
of scope for this phase. This module defines only the storage *interface*
now so that:

  1. `LOCAL_STORAGE_ROOT` has somewhere real to be created/validated at
     startup (see `ensure_storage_root_exists`, called from `main.py`).
  2. Phase 1's upload service can depend on `StorageBackend` (an
     abstraction) rather than on `open()`/`pathlib` calls scattered through
     route handlers — keeping storage swappable (e.g. for S3/R2 later)
     without changing callers, per the "services coordinate everything"
     rule in MY_PROJECT_ARCHITECTURE.md.

Phase 1 implements `save()`, `get_file_path()`, and `delete()` on
`LocalStorageBackend` against this interface.
"""

import logging
from abc import ABC, abstractmethod
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


class StorageBackend(ABC):
    """
    Abstract storage interface.

    Any storage backend (local filesystem now; S3/R2 possible later)
    implements these three operations. Callers (services, in Phase 1+)
    depend on this interface, never on a concrete backend directly.
    """

    @abstractmethod
    async def save(self, file_content: bytes, destination_path: str) -> str:
        """Persist file bytes and return a retrievable reference (URL/path)."""
        raise NotImplementedError

    @abstractmethod
    async def get_file_path(self, stored_path: str) -> Path:
        """Resolve a stored reference back to a readable local path."""
        raise NotImplementedError

    @abstractmethod
    async def delete(self, stored_path: str) -> None:
        """Remove a previously stored file."""
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend for document uploads."""

    def __init__(self, root: str | None = None) -> None:
        self.root = Path(root or settings.local_storage_root)
        self.root.mkdir(parents=True, exist_ok=True)

    async def save(self, file_content: bytes, destination_path: str) -> str:
        target_path = self.root / destination_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(file_content)
        return str(target_path)

    async def get_file_path(self, stored_path: str) -> Path:
        path = Path(stored_path)
        if not path.is_absolute():
            path = self.root / stored_path
        return path

    async def delete(self, stored_path: str) -> None:
        path = await self.get_file_path(stored_path)
        if path.exists():
            path.unlink()


def ensure_storage_root_exists() -> None:
    """
    Create the local storage root directory if it doesn't exist yet.

    Safe to call on every startup (idempotent). This is the one piece of
    storage behavior that genuinely belongs to Phase 0: the app should
    boot into a filesystem state Phase 1's upload code can rely on.
    """
    root = Path(settings.local_storage_root)
    root.mkdir(parents=True, exist_ok=True)
    logger.info("Storage root ensured", extra={"path": str(root)})
