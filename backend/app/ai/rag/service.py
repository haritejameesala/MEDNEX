from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sentence_transformers import SentenceTransformer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_provider import LLMProvider
from app.core.qdrant_client import qdrant_client
from app.models import (
    Embedding,
    MedicalCondition,
    Medication,
    Patient,
)


@dataclass
class RetrievedChunk:
    chunk_text: str
    score: float
    metadata: dict[str, Any]


class RAGService:
    """
    Retrieval-Augmented Generation over patient records + Qdrant.
    """

    def __init__(self):
        self.embedding_model = SentenceTransformer("BAAI/bge-m3")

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

    def embed_query(self, query: str):

        return self.embedding_model.encode(
            query,
            normalize_embeddings=True,
        ).tolist()

    def retrieve_qdrant_chunks(
        self,
        *,
        patient_id: UUID,
        query: str,
        limit: int = 5,
    ) -> list[RetrievedChunk]:

        vector = self.embed_query(query)

        result = qdrant_client.query_points(
            collection_name="healthos_documents",
            query=vector,
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )

        chunks = []

        for point in result.points:

            payload = point.payload or {}

            if str(payload.get("patient_id")) != str(patient_id):
                continue

            chunks.append(
                RetrievedChunk(
                    chunk_text=payload.get("text", ""),
                    score=float(point.score),
                    metadata={
                        "document_id": payload.get("document_id"),
                        "chunk_number": payload.get("chunk_number"),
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

        answer = LLMProvider.generate(
            prompt=prompt,
            temperature=0.1,
            max_tokens=900,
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