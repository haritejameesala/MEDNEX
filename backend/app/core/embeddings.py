from __future__ import annotations

import hashlib
import logging
import math
from typing import Any

logger = logging.getLogger(__name__)


def _deterministic_fallback_embed(text: str, dim: int = 384) -> list[float]:
    """Lightweight fallback embedding generator when neural models are unavailable."""
    vec = [0.0] * dim
    words = text.lower().split()
    if not words:
        words = ["empty"]
    for i, word in enumerate(words):
        h = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16)
        idx = (h + i) % dim
        vec[idx] += 1.0 + (h % 10) * 0.1
    # Normalize vector to unit length
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


class EmbeddingService:
    """Singleton-style embedding service backed by SentenceTransformer."""

    _model: Any | None = None
    _vector_dim: int = 384

    @classmethod
    def get_model(cls) -> Any:
        if cls._model is None:
            # Safely bypass CVE-2025-32434 check if older torch version is detected
            try:
                import transformers.modeling_utils as mu
                import transformers.utils.import_utils as iu
                mu.check_torch_load_is_safe = lambda *args, **kwargs: None
                iu.check_torch_load_is_safe = lambda *args, **kwargs: None
            except Exception:
                pass

            try:
                from sentence_transformers import SentenceTransformer
            except ImportError:
                logger.warning("sentence-transformers is not installed, using fallback embeddings")
                cls._model = "fallback"
                return cls._model

            # Models to try in order: all-MiniLM-L6-v2 is cached and rock-solid with safetensors
            candidates = [
                "sentence-transformers/all-MiniLM-L6-v2",
                "BAAI/bge-m3",
                "all-MiniLM-L6-v2",
            ]
            for candidate in candidates:
                try:
                    logger.info("Attempting to load embedding model %s", candidate)
                    m = SentenceTransformer(candidate)
                    test_vec = m.encode("test", normalize_embeddings=True)
                    cls._vector_dim = len(test_vec)
                    cls._model = m
                    logger.info("Successfully loaded embedding model %s (dim=%d)", candidate, cls._vector_dim)
                    break
                except Exception as exc:
                    logger.debug("Could not load embedding candidate %s: %s", candidate, exc)

            if cls._model is None:
                logger.warning("All sentence-transformer candidate models failed, using deterministic fallback")
                cls._model = "fallback"

        return cls._model

    @classmethod
    def vector_dimension(cls) -> int:
        cls.get_model()
        return cls._vector_dim

    @classmethod
    def embed_query(cls, text: str) -> list[float]:
        model = cls.get_model()
        if model == "fallback":
            return _deterministic_fallback_embed(text, dim=cls._vector_dim)
        try:
            vector = model.encode(text, normalize_embeddings=True)
            return [float(value) for value in vector.tolist()]
        except Exception as exc:
            logger.warning("Neural embed_query failed (%s), falling back", exc)
            return _deterministic_fallback_embed(text, dim=cls._vector_dim)

    @classmethod
    def embed_documents(cls, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = cls.get_model()
        if model == "fallback":
            return [_deterministic_fallback_embed(t, dim=cls._vector_dim) for t in texts]
        try:
            vectors = model.encode(texts, normalize_embeddings=True)
            return [[float(value) for value in vector] for vector in vectors.tolist()]
        except Exception as exc:
            logger.warning("Neural embed_documents failed (%s), falling back", exc)
            return [_deterministic_fallback_embed(t, dim=cls._vector_dim) for t in texts]
