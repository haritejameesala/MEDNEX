"""Compatibility wrapper for the shared Qdrant client."""

import logging

from app.core.qdrant import get_client

logger = logging.getLogger(__name__)

try:
    qdrant_client = get_client()
except Exception:  # pragma: no cover - defensive fallback for optional deps
    qdrant_client = None


def check_qdrant_connection() -> bool:
    """Return True when Qdrant responds to a lightweight request."""
    if qdrant_client is None:
        return False
    try:
        qdrant_client.get_collections()
        return True
    except Exception:
        logger.exception("Qdrant connectivity check failed")
        return False
