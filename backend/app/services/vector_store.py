from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from app.core.embeddings import EmbeddingService
from app.core.qdrant import get_client, create_collection_if_not_exists

logger = logging.getLogger(__name__)


class VectorStoreError(RuntimeError):
    """Raised when Qdrant indexing or retrieval fails."""


class VectorStoreService:
    """Thin service that wraps Qdrant for document chunk storage and search."""

    def __init__(self, client: Any | None = None) -> None:
        self.client = client or get_client()
        self.embedding_service = EmbeddingService

    def add_documents(
        self,
        *,
        documents: list[dict[str, Any]],
        collection_name: str | None = None,
    ) -> list[str]:
        if not documents:
            return []

        create_collection_if_not_exists(collection_name=collection_name)
        points: list[dict[str, Any]] = []
        texts = [document.get("text") for document in documents if document.get("text")]
        embeddings = self.embedding_service.embed_documents(texts) if texts else []

        for index, document in enumerate(documents):
            text = document.get("text") or ""
            if not text.strip():
                continue

            vector = embeddings[index] if index < len(embeddings) else self.embedding_service.embed_documents([text])[0]
            payload = self._build_payload(document, chunk_index=int(document.get("chunk_index", index)))
            payload["text"] = text
            payload["page_number"] = document.get("page_number")
            point_id = self._prepare_point_id(document.get("id") or document.get("document_id"))
            points.append({"id": point_id, "vector": vector, "payload": payload})

        if points:
            try:
                self.client.upsert(collection_name=collection_name or self._collection_name(), points=points)
            except Exception as exc:
                logger.exception("Failed to upsert document vectors")
                raise VectorStoreError(str(exc)) from exc
        return [point["id"] for point in points]

    def delete_document(self, *, document_id: UUID | str, collection_name: str | None = None) -> None:
        try:
            self.client.delete(
                collection_name=collection_name or self._collection_name(),
                points_selector={"filter": {"must": [{"key": "document_id", "match": {"value": str(document_id)}}]}},
            )
        except Exception as exc:  # pragma: no cover - defensive logging
            logger.exception("Failed to delete vector chunks for document %s", document_id)
            raise VectorStoreError(str(exc)) from exc

    def delete_patient_documents(self, *, patient_id: UUID | str, collection_name: str | None = None) -> None:
        try:
            self.client.delete(
                collection_name=collection_name or self._collection_name(),
                points_selector={"filter": {"must": [{"key": "patient_id", "match": {"value": str(patient_id)}}]}},
            )
        except Exception as exc:
            logger.exception("Failed to delete vector chunks for patient %s", patient_id)
            raise VectorStoreError(str(exc)) from exc

    def search(
        self,
        *,
        patient_id: UUID | str,
        query: str,
        limit: int = 5,
        collection_name: str | None = None,
    ) -> list[dict[str, Any]]:
        try:
            vector = self.embedding_service.embed_query(query)
            result = self.client.query_points(
                collection_name=collection_name or self._collection_name(),
                query=vector,
                limit=limit,
                with_payload=True,
                with_vectors=False,
                query_filter={"must": [{"key": "patient_id", "match": {"value": str(patient_id)}}]},
            )
        except Exception as exc:
            logger.exception("Vector search failed for patient %s", patient_id)
            raise VectorStoreError(str(exc)) from exc

        return [self._normalize_result(point) for point in getattr(result, "points", [])]

    def upsert(
        self,
        *,
        chunks: list[dict[str, Any]],
        collection_name: str | None = None,
    ) -> list[str]:
        if not chunks:
            return []

        create_collection_if_not_exists(collection_name=collection_name)
        points: list[dict[str, Any]] = []
        texts = [chunk["text"] for chunk in chunks if chunk.get("text")]
        embeddings = self.embedding_service.embed_documents(texts) if texts else []

        for index, chunk in enumerate(chunks):
            text = chunk.get("text") or ""
            if not text.strip():
                continue
            vector = embeddings[index] if index < len(embeddings) else self.embedding_service.embed_documents([text])[0]
            payload = self._build_payload(chunk, chunk_index=int(chunk.get("chunk_index", index)))
            payload["text"] = text
            payload["page_number"] = chunk.get("page_number")
            point_id = self._prepare_point_id(chunk.get("id"))
            points.append({"id": point_id, "vector": vector, "payload": payload})

        if points:
            try:
                self.client.upsert(collection_name=collection_name or self._collection_name(), points=points)
            except Exception as exc:
                logger.exception("Failed to upsert vector chunks")
                raise VectorStoreError(str(exc)) from exc
        return [point["id"] for point in points]

    def _build_payload(self, item: dict[str, Any], *, chunk_index: int) -> dict[str, Any]:
        metadata = {
            "document_id": str(item.get("document_id") or ""),
            "patient_id": str(item.get("patient_id") or ""),
            "visit_id": str(item.get("visit_id") or ""),
            "hospital_id": str(item.get("hospital_id") or ""),
            "doctor_id": str(item.get("doctor_id") or ""),
            "user_id": str(item.get("user_id") or ""),
            "document_type": item.get("document_type") or "",
            "file_name": item.get("file_name") or "",
            "chunk_index": int(chunk_index),
            "page_number": item.get("page_number"),
            "created_at": item.get("created_at") or datetime.now(timezone.utc).isoformat(),
        }
        return {**metadata, **(item.get("metadata") or {})}

    def _normalize_result(self, point: Any) -> dict[str, Any]:
        payload = dict(point.payload or {})
        return {
            "id": getattr(point, "id", None),
            "score": float(getattr(point, "score", 0.0)),
            "text": payload.get("text", ""),
            "metadata": payload,
        }

    def _prepare_point_id(self, candidate_id: Any | None) -> str:
        if candidate_id is None:
            return str(uuid.uuid4())
        try:
            return str(UUID(str(candidate_id)))
        except Exception:
            return str(uuid.uuid4())

    def _collection_name(self) -> str:
        from app.config import settings

        return settings.qdrant_collection_name
