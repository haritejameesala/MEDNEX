from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.embeddings import EmbeddingService
from app.core.llm_provider import LLMProvider
from app.models import (
    Embedding,
    MedicalCondition,
    Medication,
    Patient,
)
from app.services.vector_store import VectorStoreService

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_text: str
    score: float
    metadata: dict[str, Any]


class RAGService:
    """
    Retrieval-Augmented Generation over patient records + Qdrant.
    """

    def __init__(self, vector_store: VectorStoreService | None = None):
        self.vector_store = vector_store or VectorStoreService()

    async def retrieve_patient_context(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
    ) -> dict[str, Any]:

        patient = (
            await db.execute(
                select(Patient).where(Patient.id == patient_id)
            )
        ).scalar_one_or_none()

        medications = (
            await db.execute(
                select(Medication).where(
                    Medication.patient_id == patient_id
                )
            )
        ).scalars().all()

        conditions = (
            await db.execute(
                select(MedicalCondition).where(
                    MedicalCondition.patient_id == patient_id
                )
            )
        ).scalars().all()

        embeddings = (
            await db.execute(
                select(Embedding).where(
                    Embedding.patient_id == patient_id
                )
            )
        ).scalars().all()

        return {
            "patient": patient,
            "medications": medications,
            "conditions": conditions,
            "embeddings": embeddings,
        }

    def embed_query(self, query: str) -> list[float]:
        return EmbeddingService.embed_query(query)

    def retrieve_qdrant_chunks(
        self,
        *,
        patient_id: UUID,
        query: str,
        limit: int = 5,
    ) -> list[RetrievedChunk]:

        results = self.vector_store.search(patient_id=patient_id, query=query, limit=limit)
        chunks: list[RetrievedChunk] = []

        for point in results:
            payload = point.get("metadata") or {}
            chunks.append(
                RetrievedChunk(
                    chunk_text=point.get("text", ""),
                    score=float(point.get("score", 0.0)),
                    metadata={
                        "document_id": payload.get("document_id"),
                        "chunk_number": payload.get("chunk_index"),
                        "file_name": payload.get("file_name"),
                        "page_number": payload.get("page_number"),
                    },
                )
            )

        return chunks

    def retrieve_sql_chunks(
        self,
        *,
        query: str,
        embeddings: list[Embedding],
        limit: int = 5,
    ) -> list[RetrievedChunk]:
        """Fallback retrieval from SQL-stored chunks if Qdrant is empty/offline."""
        query_vector = self.embed_query(query)
        scored: list[RetrievedChunk] = []
        for row in embeddings:
            text = (row.chunk_text or "").strip()
            if not text or self._looks_like_pdf_internals(text):
                continue
            metadata = row.chunk_metadata or {}
            vector = metadata.get("embedding_vector") or []
            if not vector or len(vector) != len(query_vector):
                continue
            dot = sum(float(a) * float(b) for a, b in zip(query_vector, vector))
            norm_a = sum(float(a) ** 2 for a in query_vector) ** 0.5
            norm_b = sum(float(b) ** 2 for b in vector) ** 0.5
            score = dot / (norm_a * norm_b) if norm_a and norm_b else 0.0
            if score > 0:
                scored.append(RetrievedChunk(
                    chunk_text=text,
                    score=score,
                    metadata={
                        "document_id": str(row.document_id),
                        "chunk_number": row.chunk_number,
                        "file_name": metadata.get("file_name"),
                        "page_number": metadata.get("page_number"),
                    },
                ))
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:limit]

    @staticmethod
    def _looks_like_pdf_internals(text: str) -> bool:
        sample = (text or "").strip()[:5000].lower()
        markers = ("%pdf-", "endobj", "endstream", "/basefont", "/subtype /type")
        return not sample or sum(marker in sample for marker in markers) >= 2

    def build_prompt(
        self,
        *,
        question: str,
        patient_context: dict[str, Any],
        chunks: list[RetrievedChunk],
    ) -> str:

        patient = patient_context["patient"]

        meds = patient_context["medications"]

        conds = patient_context["conditions"]

        evidence = []

        for i, chunk in enumerate(chunks, start=1):
            evidence.append(
                {
                    "citation": f"[{i}]",
                    "score": round(chunk.score, 4),
                    "text": chunk.chunk_text,
                }
            )

        return f"""
You are an expert medical assistant.

Use ONLY the supplied evidence.

Never hallucinate.

If the answer cannot be found,
say that there is insufficient information.

Patient

{patient}

Medications

{meds}

Conditions

{conds}

Evidence

{json.dumps(evidence, indent=2)}

Question

{question}

Return a concise answer with inline citations
such as [1], [2].
"""

    async def answer_question(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        question: str,
    ) -> dict[str, Any]:
        patient_context = await self.retrieve_patient_context(db=db, patient_id=patient_id)

        chunks: list[RetrievedChunk] = []
        try:
            chunks = self.retrieve_qdrant_chunks(patient_id=patient_id, query=question)
        except Exception as exc:
            logger.warning(
                "Qdrant retrieval unavailable patient_id=%s error_type=%s",
                patient_id, type(exc).__name__,
            )

        if not chunks:
            chunks = self.retrieve_sql_chunks(
                query=question,
                embeddings=patient_context.get("embeddings", []),
            )

        prompt = self.build_prompt(
            question=question,
            patient_context=patient_context,
            chunks=chunks,
        )

        fallback_reason = None
        try:
            answer = LLMProvider.generate(prompt=prompt, temperature=0.1, max_tokens=900)
            if not answer.strip():
                raise RuntimeError("LLM provider returned an empty response")
        except Exception as exc:
            fallback_reason = type(exc).__name__
            logger.warning(
                "RAG LLM unavailable patient_id=%s error_type=%s",
                patient_id, fallback_reason,
            )
            evidence_lines = [f"[{i}] {chunk.chunk_text}" for i, chunk in enumerate(chunks[:3], start=1)]
            patient = patient_context.get("patient")
            answer = (
                f"Retrieved context for {patient.full_name if patient else 'patient'}:\\n\\n"
                + ("\\n".join(evidence_lines) if evidence_lines else "No relevant document evidence was found. Check that the PDF has extractable text and has been reprocessed.")
                + "\\n\\n*(Grounded fallback response: the generative AI provider was unavailable. Check GROQ_API_KEY and GROQ_MODEL.)*"
            )

        return {
            "patient_id": str(patient_id),
            "answer": answer,
            "mode": "groq" if fallback_reason is None else "fallback",
            "fallback_reason": fallback_reason,
            "citations": [
                {
                    "citation": f"[{i}]",
                    "score": round(chunk.score, 4),
                    "text": chunk.chunk_text,
                    "file_name": chunk.metadata.get("file_name"),
                }
                for i, chunk in enumerate(chunks, start=1)
            ],
        }
