from __future__ import annotations


class MednexException(Exception):
    """Base exception for domain-specific backend failures."""


class VectorStoreException(MednexException):
    """Raised when Qdrant indexing or retrieval fails."""


class EmbeddingException(MednexException):
    """Raised when embedding generation fails."""


class DocumentProcessingException(MednexException):
    """Raised when document processing cannot complete."""
