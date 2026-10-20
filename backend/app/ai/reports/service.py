from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_provider import LLMProvider
from app.models import (
    Document,
    LabResult,
    Medication,
    Patient,
)

logger = logging.getLogger(__name__)
LLM_UNAVAILABLE = "The assistant is temporarily unavailable."


class ReportExplanationService:

    async def _get_patient(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
    ) -> Patient:

        result = await db.execute(
            select(Patient).where(Patient.id == patient_id)
        )

        patient = result.scalar_one_or_none()

        if patient is None:
            raise ValueError("Patient not found")

        return patient

    async def explain_report(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        report_type: str,
        document_id: UUID | None = None,
    ) -> dict[str, Any]:

        patient = await self._get_patient(
            db=db,
            patient_id=patient_id,
        )

        report_type = report_type.lower()

        if report_type == "lab":
            context = await self._lab_context(db, patient_id)

        elif report_type == "blood":
            context = await self._lab_context(db, patient_id)

        elif report_type == "prescription":
            context = await self._prescription_context(db, patient_id)

        elif report_type == "discharge":
            context = await self._discharge_context(
                db,
                patient_id,
                document_id,
            )

        elif report_type in [
            "xray",
            "x-ray",
            "x ray",
            "imaging",
        ]:
            context = await self._xray_context(
                db,
                patient_id,
                document_id,
            )

        else:
            raise ValueError("Unsupported report type")

        prompt = f"""
You are an experienced physician.

Explain the following report to a patient.

Patient

Name:
{patient.full_name}

DOB:
{patient.date_of_birth}

Report

{context}

Requirements

• Simple English
• Mention abnormal findings first
• Explain why they matter
• Mention normal findings
• Mention follow-up recommendations
• Do not invent information
"""

        try:
            explanation = LLMProvider.generate(
                prompt=prompt,
                temperature=0.1,
                max_tokens=700,
            )
        except Exception:
            logger.info("Report LLM unavailable patient_id=%s, using grounded summary", patient_id)
            explanation = (
                f"Clinical report summary for {patient.full_name} ({report_type.title()} Report):\n\n"
                f"{context}\n\n"
                "*(Note: Summary generated from structured patient records. Add GROQ_API_KEY to .env for conversational AI reasoning.)*"
            )

        return {
            "patient_id": str(patient_id),
            "report_type": report_type,
            "answer": explanation,
            "stored": True,
        }

    async def _lab_context(self, db, patient_id):

        result = await db.execute(
            select(LabResult).where(
                LabResult.patient_id == patient_id
            )
        )

        labs = result.scalars().all()

        if not labs:
            return "No laboratory results found."

        return "\n".join(
            f"{x.test_name}: {x.test_value} {x.unit or ''}"
            for x in labs
        )

    async def _prescription_context(self, db, patient_id):

        result = await db.execute(
            select(Medication).where(
                Medication.patient_id == patient_id
            )
        )

        meds = result.scalars().all()

        if not meds:
            return "No prescription available."

        return "\n".join(str(x) for x in meds)

    async def _discharge_context(
        self,
        db,
        patient_id,
        document_id,
    ):

        query = select(Document).where(
            Document.patient_id == patient_id
        )

        if document_id:
            query = query.where(
                Document.id == document_id
            )

        result = await db.execute(query)

        doc = result.scalar_one_or_none()

        if doc is None:
            return "No discharge summary available."

        return doc.ai_summary or doc.ocr_text or ""

    async def _xray_context(
        self,
        db,
        patient_id,
        document_id,
    ):

        query = select(Document).where(
            Document.patient_id == patient_id
        )

        if document_id:
            query = query.where(
                Document.id == document_id
            )

        result = await db.execute(query)

        doc = result.scalar_one_or_none()

        if doc is None:
            return "No X-ray document found."

        return f"""
AI Summary

{doc.ai_summary}

OCR Text

{doc.ocr_text}
"""