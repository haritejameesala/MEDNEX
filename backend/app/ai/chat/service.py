from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_provider import LLMProvider
from app.models import (
    ChatHistory,
    MedicalCondition,
    Medication,
    Patient,
)


class ChatService:
    """
    Grounded medical chat service.
    Answers only from patient records.
    """

    async def _patient_context(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
    ) -> dict[str, Any]:

        patient_result = await db.execute(
            select(Patient).where(Patient.id == patient_id)
        )
        patient = patient_result.scalar_one_or_none()

        medication_result = await db.execute(
            select(Medication).where(Medication.patient_id == patient_id)
        )
        medications = medication_result.scalars().all()

        condition_result = await db.execute(
            select(MedicalCondition).where(
                MedicalCondition.patient_id == patient_id
            )
        )
        conditions = condition_result.scalars().all()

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
            "history": history,
        }

    def _build_prompt(
        self,
        *,
        question: str,
        context: dict[str, Any],
    ) -> str:

        patient = context["patient"]
        medications = context["medications"]
        conditions = context["conditions"]
        history = context["history"]

        lines = []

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

        if history:
            lines.append("\nPrevious Conversation:")
            for msg in reversed(history):
                lines.append(f"{msg.role}: {msg.message}")

        return f"""
You are an experienced clinical assistant.

Rules:

- Answer ONLY using the supplied patient records.
- Never hallucinate.
- If information is missing, explicitly say so.
- Explain in language understandable by patients.
- Do not invent medications or diagnoses.

Patient Records

{chr(10).join(lines)}

Question

{question}
"""

    def _build_citations(
        self,
        *,
        context: dict[str, Any],
    ):

        citations = []

        patient = context["patient"]

        if patient:
            citations.append(
                {
                    "label": "Patient",
                    "text": f"{patient.full_name} ({patient.date_of_birth})",
                }
            )

        for med in context["medications"][:5]:
            citations.append(
                {
                    "label": "Medication",
                    "text": str(med),
                }
            )

        for cond in context["conditions"][:5]:
            citations.append(
                {
                    "label": "Condition",
                    "text": str(cond),
                }
            )

        return citations

    async def send_message(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        user_id: UUID,
        question: str,
    ):

        context = await self._patient_context(
            db=db,
            patient_id=patient_id,
        )

        prompt = self._build_prompt(
            question=question,
            context=context,
        )

        db.add(
            ChatHistory(
                patient_id=patient_id,
                user_id=user_id,
                role="user",
                message=question,
                retrieved_context={"source": "patient_records"},
            )
        )

        try:

            answer = LLMProvider.generate(
                prompt=prompt,
                temperature=0.1,
                max_tokens=700,
            )

        except Exception as exc:

            answer = f"LLM Error: {exc}"

        db.add(
            ChatHistory(
                patient_id=patient_id,
                user_id=user_id,
                role="assistant",
                message=answer,
                retrieved_context={
                    "source": "patient_records",
                    "prompt": prompt,
                },
            )
        )

        await db.commit()

        return {
            "patient_id": str(patient_id),
            "answer": answer,
            "citations": self._build_citations(context=context),
            "stored": True,
        }