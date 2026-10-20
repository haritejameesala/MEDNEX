from __future__ import annotations

import json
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
    ):

        patient_context = await self.retrieve_patient_context(
            db=db,
            patient_id=patient_id,
        )

        chunks = self.retrieve_qdrant_chunks(
            patient_id=patient_id,
            query=question,
        )

        prompt = self.build_prompt(
            question=question,
            patient_context=patient_context,
            chunks=chunks,
        )

        try:
            answer = LLMProvider.generate(
                prompt=prompt,
                temperature=0.1,
                max_tokens=900,
            )
        except Exception:
            evidence_lines = [f"[{i}] {chunk.chunk_text}" for i, chunk in enumerate(chunks[:3], start=1)]
            answer = (
                f"Retrieved context for {patient_context.get('patient').full_name if patient_context.get('patient') else 'patient'}:\n\n"
                + ("\n".join(evidence_lines) if evidence_lines else "No specific document evidence found.")
                + "\n\n*(Note: Add GROQ_API_KEY to .env for generative clinical reasoning.)*"
            )

        return {
            "patient_id": str(patient_id),
            "answer": answer,
            "citations": [
                {
                    "citation": f"[{i}]",
                    "score": round(chunk.score, 4),
                    "text": chunk.chunk_text,
                }
                for i, chunk in enumerate(chunks, start=1)
            ],
        }