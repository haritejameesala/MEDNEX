from __future__ import annotations

import logging
import uuid
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.qdrant_client import qdrant_client
from app.models import Embedding

try:
    from qdrant_client.http import models as qdrant_models
except ImportError:  # pragma: no cover - optional dependency
    qdrant_models = None

logger = logging.getLogger(__name__)


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    """Split OCR text into overlapping chunks for embedding."""
    if not text.strip():
        return []

    words = text.split()
    if len(words) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        if end == len(words):
            break
        start += max(1, chunk_size - overlap)

    return chunks


class BGEEmbeddingService:
    """Lazy-loaded embedding service using BGE-M3 via sentence-transformers."""

    def __init__(self, model_name: str = "BAAI/bge-m3") -> None:
        self.model_name = model_name
        self._model: Any | None = None

    def _load_model(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load_model()
        return model.encode(texts, normalize_embeddings=True).tolist()

    async def generate_and_store(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        patient_id: UUID,
        text: str,
        chunk_size: int = 500,
        overlap: int = 80,
    ) -> list[Embedding]:
        chunks = chunk_text(text, chunk_size=chunk_size, overlap=overlap)
        if not chunks:
            return []

        embeddings = self.embed_texts(chunks)
        if embeddings:
            vector_size = len(embeddings[0])
            collections = qdrant_client.get_collections().collections
            if not any(collection.name == "mednex_documents" for collection in collections):
                if qdrant_models is None:
                    logger.warning("qdrant_client is unavailable; skipping collection creation")
                else:
                    qdrant_client.create_collection(
                        collection_name="mednex_documents",
                        vectors_config=qdrant_models.VectorParams(size=vector_size, distance=qdrant_models.Distance.COSINE),
                    )

        stored_embeddings: list[Embedding] = []

        for index, (chunk, vector) in enumerate(zip(chunks, embeddings, strict=False)):
            vector_id = str(uuid.uuid4())
            qdrant_client.upsert(
                collection_name="mednex_documents",
                points=[
                    {
                        "id": vector_id,
                        "vector": vector,
                        "payload": {
                            "document_id": str(document_id),
                            "patient_id": str(patient_id),
                            "visit_id": "",
                            "hospital_id": "",
                            "doctor_id": "",
                            "user_id": "",
                            "document_type": "",
                            "file_name": "",
                            "chunk_index": index,
                            "page_number": None,
                            "created_at": "",
                            "text": chunk,
                        },
                    }
                ],
            )

            embedding_record = Embedding(
                document_id=document_id,
                patient_id=patient_id,
                chunk_number=index,
                chunk_text=chunk,
                vector_id=vector_id,
                chunk_metadata={
                    "document_id": str(document_id),
                    "patient_id": str(patient_id),
                    "chunk_number": index,
                },
            )
            db.add(embedding_record)
            stored_embeddings.append(embedding_record)

        await db.commit()
        return stored_embeddings
