from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.chunking import chunk_text
from app.core.embeddings import EmbeddingService
from app.core.llm_provider import LLMProvider
from app.models import ChatHistory, Document, Embedding, MedicalCondition, Medication, Patient

logger = logging.getLogger(__name__)
LLM_UNAVAILABLE = "The assistant is temporarily unavailable."


@dataclass
class RetrievedChunk:
    chunk_text: str
    score: float
    metadata: dict[str, Any]


class ChatService:
    """Patient-focused question answering over uploaded documents and records."""

    async def _patient_context(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
    ) -> dict[str, Any]:
        patient_result = await db.execute(select(Patient).where(Patient.id == patient_id))
        patient = patient_result.scalar_one_or_none()

        medication_result = await db.execute(select(Medication).where(Medication.patient_id == patient_id))
        medications = medication_result.scalars().all()

        condition_result = await db.execute(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id))
        conditions = condition_result.scalars().all()

        document_result = await db.execute(
            select(Document)
            .where(Document.patient_id == patient_id)
            .order_by(Document.created_at.desc())
        )
        documents = document_result.scalars().all()

        history_result = await db.execute(
            select(ChatHistory)
            .where(ChatHistory.patient_id == patient_id)
            .order_by(ChatHistory.created_at.desc())
            .limit(10)
        )
        history = history_result.scalars().all()

        return {
            "patient": patient,
            "medications": medications,
            "conditions": conditions,
            "documents": documents,
            "history": history,
        }

    @staticmethod
    def _looks_like_pdf_internals(text: str) -> bool:
        sample = (text or "").strip()[:5000].lower()
        if not sample:
            return True
        markers = ("%pdf-", "/basefont", "endobj", "endstream", "/winansiencoding", "/subtype /type1")
        marker_hits = sum(marker in sample for marker in markers)
        # Avoid indexing raw PDF object dictionaries as if they were clinical text.
        return marker_hits >= 2 or ("%pdf-" in sample and "endobj" in sample)

    async def index_patient_documents(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
    ) -> dict[str, Any]:
        """Idempotently index valid document text into SQL-backed embeddings."""
        document_result = await db.execute(
            select(Document)
            .where(Document.patient_id == patient_id)
            .order_by(Document.created_at.asc())
        )
        documents = document_result.scalars().all()
        indexed_documents = 0
        indexed_chunks = 0

        for document in documents:
            text = (document.ocr_text or "").strip()
            if not text or self._looks_like_pdf_internals(text):
                continue

            existing_result = await db.execute(
                select(Embedding).where(Embedding.document_id == document.id)
            )
            existing = existing_result.scalars().all()
            if existing and all(
                not self._looks_like_pdf_internals(
                    getattr(row, "chunk_text", "")
                )
                for row in existing
            ):
                continue

            # Replace only this document's stale/binary chunks; do not duplicate
            # valid existing chunks on every chat message.
            for row in existing:
                await db.delete(row)

            chunks = chunk_text(text, chunk_size=4, overlap=1)
            if not chunks:
                continue
            vectors = EmbeddingService.embed_documents(chunks)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                db.add(
                    Embedding(
                        document_id=document.id,
                        patient_id=patient_id,
                        chunk_number=index,
                        vector_id=f"mysql-{uuid4()}",
                        chunk_text=chunk,
                        chunk_metadata={
                            "document_id": str(document.id),
                            "patient_id": str(patient_id),
                            "visit_id": str(document.visit_id) if document.visit_id else None,
                            "file_name": document.original_filename,
                            "document_type": document.document_type,
                            "embedding_vector": vector,
                        },
                    )
                )
                indexed_chunks += 1
            indexed_documents += 1

        await db.commit()
        return {
            "patient_id": str(patient_id),
            "indexed_documents": indexed_documents,
            "indexed_chunks": indexed_chunks,
            "stored": True,
        }

    async def retrieve_relevant_chunks(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        question: str,
        limit: int = 5,
    ) -> list[RetrievedChunk]:
        embedding_result = await db.execute(
            select(Embedding)
            .where(Embedding.patient_id == patient_id)
            .order_by(Embedding.chunk_number.asc())
        )
        embeddings = embedding_result.scalars().all()

        if not embeddings:
            return []

        query_vector = EmbeddingService.embed_query(question)
        scored_chunks: list[tuple[float, RetrievedChunk]] = []

        for embedding in embeddings:
            if self._looks_like_pdf_internals(embedding.chunk_text):
                continue
            vector = (embedding.chunk_metadata or {}).get("embedding_vector") or []
            if not vector:
                continue
            score = self._cosine_similarity(query_vector, vector)
            if score <= 0:
                continue
            scored_chunks.append(
                (
                    score,
                    RetrievedChunk(
                        chunk_text=embedding.chunk_text,
                        score=score,
                        metadata=embedding.chunk_metadata or {},
                    ),
                )
            )

        scored_chunks.sort(key=lambda item: item[0], reverse=True)
        return [chunk for _, chunk in scored_chunks[:limit]]

    def _build_prompt(
        self,
        *,
        question: str,
        context: dict[str, Any],
        chunks: list[RetrievedChunk],
    ) -> str:
        patient = context["patient"]
        medications = context["medications"]
        conditions = context["conditions"]
        documents = context.get("documents", [])
        history = context["history"]

        lines: list[str] = []
        if patient:
            lines.append(f"Patient: {patient.full_name}")
            lines.append(f"DOB: {patient.date_of_birth}")

        if medications:
            lines.append("\nCurrent Medications:")
            for med in medications:
                lines.append(f"- {med}")

        if conditions:
            lines.append("\nMedical Conditions:")
            for cond in conditions:
                lines.append(f"- {cond}")

        if documents:
            lines.append("\nUploaded Documents:")
            for document in documents[:5]:
                lines.append(f"- {document.original_filename} ({document.processing_status})")

        if history:
            lines.append("\nPrevious Conversation:")
            for msg in reversed(history):
                lines.append(f"{msg.role}: {msg.message}")

        evidence_lines = []
        for index, chunk in enumerate(chunks, start=1):
            evidence_lines.append(f"[{index}] {chunk.chunk_text}")

        return f"""
You are an experienced clinical assistant.

Rules:
- Answer ONLY using the supplied patient records and the uploaded document evidence.
- Never hallucinate.
- If information is missing, explicitly say so.
- Explain in language understandable by patients.
- Do not invent medications or diagnoses.

Patient Records

{chr(10).join(lines)}

Document Evidence

{chr(10).join(evidence_lines) if evidence_lines else 'No document evidence was indexed yet.'}

Question

{question}
"""

    def _build_citations(
        self,
        *,
        context: dict[str, Any],
        chunks: list[RetrievedChunk] | None = None,
    ) -> list[dict[str, Any]]:
        citations: list[dict[str, Any]] = []
        patient = context["patient"]

        if patient:
            citations.append({"label": "Patient", "text": f"{patient.full_name} ({patient.date_of_birth})"})

        for med in context.get("medications", [])[:5]:
            citations.append({"label": "Medication", "text": str(med)})

        for cond in context.get("conditions", [])[:5]:
            citations.append({"label": "Condition", "text": str(cond)})

        for chunk in chunks or []:
            citations.append({
                "label": "Document Evidence",
                "text": chunk.chunk_text,
                "score": round(chunk.score, 4),
            })

        return citations

    def _cosine_similarity(self, left: list[float], right: list[float]) -> float:
        if not left or not right or len(left) != len(right):
            return 0.0

        dot_product = sum(a * b for a, b in zip(left, right))
        left_norm = sum(value * value for value in left) ** 0.5
        right_norm = sum(value * value for value in right) ** 0.5

        if left_norm == 0 or right_norm == 0:
            return 0.0

        return dot_product / (left_norm * right_norm)

    def _generate_fallback_answer(
        self,
        *,
        question: str,
        context: dict[str, Any],
        chunks: list[RetrievedChunk],
    ) -> str:
        patient = context.get("patient")
        medications = context.get("medications") or []
        conditions = context.get("conditions") or []
        documents = context.get("documents") or []

        q_lower = question.lower()
        parts: list[str] = []
        patient_name = patient.full_name if patient else "the patient"

        is_med_query = any(w in q_lower for w in ["medication", "medicine", "drug", "prescription", "dose", "rx"])
        is_condition_query = any(w in q_lower for w in ["condition", "diagnosis", "disease", "illness", "problem", "symptom"])
        is_doc_query = any(w in q_lower for w in ["document", "report", "test", "lab", "result", "record", "file", "upload"])
        is_summary_query = any(w in q_lower for w in ["summary", "summarize", "history", "overview", "who", "tell me about", "hello", "hi"])

        if chunks:
            parts.append(f"Based on the clinical records on file for {patient_name}:")
            for i, chunk in enumerate(chunks[:3], start=1):
                clean_chunk = " ".join(chunk.chunk_text.split())
                if len(clean_chunk) > 300:
                    clean_chunk = clean_chunk[:300] + "…"
                parts.append(f"• [Evidence {i}]: {clean_chunk}")
            parts.append("")

        def _format_med(m: Any) -> str:
            name = getattr(m, "medicine_name", None) or getattr(m, "name", None) or str(m)
            dose = getattr(m, "dosage", None)
            freq = getattr(m, "frequency", None)
            details = ", ".join(d for d in [dose, freq] if d)
            return f"{name} ({details})" if details else str(name)

        def _format_cond(c: Any) -> str:
            return str(getattr(c, "condition_name", None) or getattr(c, "name", None) or str(c))

        if is_med_query or (is_summary_query and medications):
            if medications:
                med_list = "\n".join(f"  - {_format_med(m)}" for m in medications)
                parts.append(f"**Current Medications for {patient_name}:**\n{med_list}")
            else:
                parts.append(f"There are currently no active medications recorded for {patient_name}.")
            parts.append("")

        if is_condition_query or (is_summary_query and conditions):
            if conditions:
                cond_list = "\n".join(f"  - {_format_cond(c)}" for c in conditions)
                parts.append(f"**Recorded Medical Conditions:**\n{cond_list}")
            else:
                parts.append(f"There are currently no active medical conditions recorded for {patient_name}.")
            parts.append("")

        if is_doc_query and documents:
            doc_list = "\n".join(f"  - {d.original_filename} ({d.document_type}, status: {d.processing_status})" for d in documents[:5])
            parts.append(f"**Uploaded Documents:**\n{doc_list}")
            parts.append("")

        if not parts:
            parts.append(f"Here is the clinical information on file for **{patient_name}**:")
            if conditions:
                parts.append(f"• **Conditions:** {', '.join(_format_cond(c) for c in conditions[:5])}")
            if medications:
                parts.append(f"• **Medications:** {', '.join(_format_med(m) for m in medications[:5])}")
            if documents:
                parts.append(f"• **Documents:** {len(documents)} document(s) uploaded ({', '.join(d.original_filename for d in documents[:3])})")
            if chunks:
                top_chunk = " ".join(chunks[0].chunk_text.split())[:250]
                parts.append(f"• **Top Clinical Extract:** \"{top_chunk}…\"")
            if not conditions and not medications and not documents:
                parts.append("No medical conditions, medications, or processed documents are currently recorded for this patient.")

        parts.append("\n*(Note: Grounded response from stored records. Add `GROQ_API_KEY` to `.env` to enable generative AI reasoning via Groq.)*")
        return "\n".join(parts).strip()

    async def send_message(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        user_id: UUID,
        question: str,
    ) -> dict[str, Any]:
        context = await self._patient_context(db=db, patient_id=patient_id)

        # Idempotent: repairs stale raw-PDF chunks and indexes any document that
        # has extracted text but no embeddings. It does not duplicate valid chunks.
        await self.index_patient_documents(db=db, patient_id=patient_id)
        context = await self._patient_context(db=db, patient_id=patient_id)

        chunks = await self.retrieve_relevant_chunks(db=db, patient_id=patient_id, question=question)
        if not chunks:
            await self.index_patient_documents(db=db, patient_id=patient_id)
            chunks = await self.retrieve_relevant_chunks(db=db, patient_id=patient_id, question=question)

        prompt = self._build_prompt(question=question, context=context, chunks=chunks)

        db.add(
            ChatHistory(
                patient_id=patient_id,
                user_id=user_id,
                role="user",
                message=question,
                retrieved_context={"source": "patient_documents"},
            )
        )

        mode = "groq"
        fallback_reason = None
        try:
            answer = LLMProvider.generate(prompt=prompt, temperature=0.1, max_tokens=700)
            if not answer.strip():
                raise RuntimeError("LLM provider returned an empty answer")
        except Exception as exc:
            # Keep clinical content and secrets out of logs; the exception class is
            # enough to distinguish provider/configuration failures during debugging.
            logger.warning("Chat LLM unavailable patient_id=%s error_type=%s", patient_id, type(exc).__name__)
            mode = "fallback"
            fallback_reason = type(exc).__name__
            answer = self._generate_fallback_answer(
                question=question,
                context=context,
                chunks=chunks,
            )

        db.add(
            ChatHistory(
                patient_id=patient_id,
                user_id=user_id,
                role="assistant",
                message=answer,
                retrieved_context={"source": "patient_documents"},
            )
        )

        await db.commit()

        return {
            "patient_id": str(patient_id),
            "answer": answer,
            "mode": mode,
            "fallback_reason": fallback_reason,
            "citations": self._build_citations(context=context, chunks=chunks),
            "stored": True,
        }