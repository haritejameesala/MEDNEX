"""
Qdrant client.

Provides a shared Qdrant client instance. Per AI_ROADMAP.md, Qdrant runs
from Phase 1 onward so there are no infrastructure surprises later, but it
is not actually used for indexing/retrieval until Phase 5 (RAG). This
module intentionally does not create collections or write vectors — that
logic belongs in app/ai/rag/ once it exists.
"""

import logging

try:
    from qdrant_client import QdrantClient
except ImportError:  # pragma: no cover - optional dependency
    QdrantClient = None

from app.config import settings

logger = logging.getLogger(__name__)

# `QdrantClient` is a thin synchronous HTTP/gRPC wrapper; instantiation
# alone does not open a network connection, so this is safe to construct
# at import time.
qdrant_client = None
if QdrantClient is not None:
    qdrant_client = QdrantClient(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
    )


def check_qdrant_connection() -> bool:
    """
    Lightweight connectivity check used by the health endpoint and by
    startup logging. Returns True if the Qdrant service responds.
    """
    if qdrant_client is None:
        return False
    try:
        qdrant_client.get_collections()
        return True
    except Exception:
        logger.exception("Qdrant connectivity check failed")
        return False
