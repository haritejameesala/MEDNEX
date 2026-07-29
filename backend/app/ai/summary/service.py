from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, MedicalCondition, Medication, Patient


class ClinicalSummaryService:
    """Create doctor and patient summaries from structured medical data."""

    async def build_patient_summary(self, *, db: AsyncSession, patient_id: UUID) -> dict[str, Any]:
        patient = await self._get_patient(db=db, patient_id=patient_id)
        medications = await self._get_medications(db=db, patient_id=patient_id)
        conditions = await self._get_conditions(db=db, patient_id=patient_id)
        documents = await self._get_documents(db=db, patient_id=patient_id)

        summary_lines = [
            f"Patient: {patient.full_name}",
            f"DOB: {patient.date_of_birth}",
            f"Gender: {patient.gender}",
        ]

        if medications:
            summary_lines.append("Medications: " + ", ".join(str(item) for item in medications[:10]))
        if conditions:
            summary_lines.append("Conditions: " + ", ".join(str(item) for item in conditions[:10]))
        if documents:
            summary_lines.append("Documents: " + ", ".join(doc.original_filename for doc in documents[:5]))

        return {
            "patient_id": str(patient_id),
            "summary_type": "patient",
            "summary": "\n".join(summary_lines),
        }

    async def build_doctor_summary(self, *, db: AsyncSession, patient_id: UUID) -> dict[str, Any]:
        patient = await self._get_patient(db=db, patient_id=patient_id)
        medications = await self._get_medications(db=db, patient_id=patient_id)
        conditions = await self._get_conditions(db=db, patient_id=patient_id)
        documents = await self._get_documents(db=db, patient_id=patient_id)

        summary_lines = [
            f"Clinical summary for {patient.full_name}",
            f"Patient DOB: {patient.date_of_birth}",
            f"Sex: {patient.gender}",
            "Key findings:",
        ]

        if medications:
            summary_lines.append(f"- Active medications: {', '.join(str(item) for item in medications[:10])}")
        if conditions:
            summary_lines.append(f"- Diagnoses/conditions: {', '.join(str(item) for item in conditions[:10])}")
        if documents:
            summary_lines.append(f"- Uploaded documents: {', '.join(doc.original_filename for doc in documents[:5])}")

        return {
            "patient_id": str(patient_id),
            "summary_type": "doctor",
            "summary": "\n".join(summary_lines),
        }

    async def _get_patient(self, *, db: AsyncSession, patient_id: UUID) -> Patient:
        result = await db.execute(select(Patient).where(Patient.id == patient_id))
        patient = result.scalar_one_or_none()
        if patient is None:
            raise ValueError("Patient not found")
        return patient

    async def _get_medications(self, *, db: AsyncSession, patient_id: UUID) -> list[Medication]:
        result = await db.execute(select(Medication).where(Medication.patient_id == patient_id))
        return result.scalars().all()

    async def _get_conditions(self, *, db: AsyncSession, patient_id: UUID) -> list[MedicalCondition]:
        result = await db.execute(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id))
        return result.scalars().all()

    async def _get_documents(self, *, db: AsyncSession, patient_id: UUID) -> list[Document]:
        result = await db.execute(select(Document).where(Document.patient_id == patient_id))
        return result.scalars().all()
