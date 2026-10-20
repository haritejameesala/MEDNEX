"""Application-level patient scoping for PHI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Doctor, Document, Patient, PatientConsent, User, Visit
from app.config import settings

STAFF_ROLES = frozenset({"admin", "doctor"})
FORBIDDEN_DETAIL = "Not authorized"
NOT_FOUND_PATIENT = "Patient not found"
NOT_FOUND_VISIT = "Visit not found"
NOT_FOUND_DOCUMENT = "Document not found"


def is_staff(user: User) -> bool:
    return (user.role or "").strip().lower() in STAFF_ROLES


def patient_in_scope(user: User, patient: Patient) -> bool:
    # Legacy staff accounts without a hospital association retain their existing
    # development behavior. Tenant-linked staff are checked asynchronously below.
    if is_staff(user) and user.hospital_id is None:
        # Preserve legacy local demo accounts in development only. Production
        # staff must be explicitly attached to a hospital tenant.
        return settings.app_env == "development"
    return patient.owner_user_id == user.id or patient.linked_user_id == user.id


def raise_forbidden() -> None:
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_DETAIL)


async def require_patient_scope(
    db: AsyncSession,
    user: User,
    patient_id: UUID,
) -> Patient:
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_PATIENT)
    if is_staff(user) and user.hospital_id is None and settings.app_env != "development":
        raise_forbidden()
    if is_staff(user) and user.hospital_id is not None:
        if patient.owner_user_id == user.id or patient.linked_user_id == user.id:
            return patient
        if (user.role or "").lower() == "admin":
            visit_id = await db.scalar(
                select(Visit.id).where(
                    Visit.patient_id == patient_id,
                    Visit.hospital_id == user.hospital_id,
                ).limit(1)
            )
            if visit_id is not None:
                return patient
        elif (user.role or "").lower() == "doctor":
            doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
            if doctor is not None:
                visit_id = await db.scalar(
                    select(Visit.id).where(
                        Visit.patient_id == patient_id,
                        Visit.hospital_id == user.hospital_id,
                        Visit.doctor_id == doctor.id,
                    ).limit(1)
                )
                if visit_id is not None:
                    return patient
        raise_forbidden()
    if not patient_in_scope(user, patient):
        raise_forbidden()
    return patient


async def require_visit_scope(
    db: AsyncSession,
    user: User,
    visit_id: UUID,
) -> Visit:
    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_VISIT)
    await require_patient_scope(db, user, visit.patient_id)
    role = (user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin", "doctor"} and user.hospital_id is not None and visit.hospital_id != user.hospital_id:
        raise_forbidden()
    return visit


async def require_document_scope(
    db: AsyncSession,
    user: User,
    document_id: UUID,
) -> Document:
    document = await db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DOCUMENT)
    await require_patient_scope(db, user, document.patient_id)
    role = (user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin", "doctor"} and user.hospital_id is not None:
        document_hospital_id = document.hospital_id
        if document_hospital_id is None and document.visit_id is not None:
            linked_visit = await db.get(Visit, document.visit_id)
            document_hospital_id = linked_visit.hospital_id if linked_visit is not None else None
        if document_hospital_id != user.hospital_id:
            raise_forbidden()
    return document


async def require_ai_processing_consent(
    db: AsyncSession,
    patient_id: UUID,
    viewer: User | None = None,
) -> PatientConsent:
    """Require explicit AI consent and broader consent when the current AI service reads cross-hospital records."""
    consent = await db.scalar(
        select(PatientConsent).where(PatientConsent.patient_id == patient_id)
    )
    if consent is None or not consent.ai_processing_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Patient permission for AI processing is not active.",
        )
    # Current AI services are scoped to the selected patient record. The separate
    # cross-hospital permission is recorded for linked-record workflows, but it
    # must not be treated as permission to aggregate records that the service
    # does not actually retrieve.
    return consent
