from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.core.embeddings import EmbeddingService

logger = logging.getLogger(__name__)

try:
    from qdrant_client import QdrantClient
    from qdrant_client.http import models as qdrant_models
except ImportError:  # pragma: no cover - optional dependency
    QdrantClient = None
    qdrant_models = None


_client: Any | None = None


def get_client() -> Any:
    """Return a shared Qdrant client instance."""
    global _client
    if _client is None:
        if QdrantClient is None:
            raise RuntimeError("qdrant-client is not installed")
        _client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
            check_compatibility=False,
        )
    return _client


def create_collection_if_not_exists(*, collection_name: str | None = None) -> None:
    """Create the vector collection on demand when it does not exist, matching embedding dim."""
    if qdrant_models is None:
        return

    client = get_client()
    target_name = collection_name or settings.qdrant_collection_name
    target_dim = EmbeddingService.vector_dimension()

    try:
        collections = client.get_collections().collections
    except Exception as exc:  # pragma: no cover - defensive logging
        logger.exception("Qdrant collection inspection failed")
        raise RuntimeError("Unable to inspect Qdrant collections") from exc

    existing = next((c for c in collections if c.name == target_name), None)
    if existing is not None:
        try:
            info = client.get_collection(target_name)
            existing_dim = None
            if hasattr(info.config.params, "vectors"):
                vectors_cfg = info.config.params.vectors
                if hasattr(vectors_cfg, "size"):
                    existing_dim = vectors_cfg.size
            if existing_dim is not None and existing_dim != target_dim:
                # If collection is empty, recreate it with the correct dimension
                points_count = getattr(info, "points_count", 0) or 0
                if points_count == 0:
                    logger.info("Recreating empty Qdrant collection %s with dimension %d (was %d)", target_name, target_dim, existing_dim)
                    client.delete_collection(target_name)
                    existing = None
        except Exception as exc:
            logger.debug("Could not inspect existing collection config: %s", exc)

    if existing is None:
        client.create_collection(
            collection_name=target_name,
            vectors_config=qdrant_models.VectorParams(size=target_dim, distance=qdrant_models.Distance.COSINE),
        )
        logger.info("Created Qdrant collection %s with vector size %d", target_name, target_dim)
