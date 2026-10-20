"""Patient-managed permissions for AI processing and cross-hospital sharing."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import PatientConsent, User
from app.services.access import require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/consent", tags=["patient consent"])


class ConsentUpdate(BaseModel):
    ai_processing_allowed: bool = False
    cross_hospital_allowed: bool = False


class ConsentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    patient_id: UUID
    ai_processing_allowed: bool
    cross_hospital_allowed: bool
    granted_by_user_id: UUID | None = None
    updated_at: datetime | None = None


def _is_patient_owner(user: User, patient) -> bool:
    return (user.role or "").lower() == "patient" and (
        patient.owner_user_id == user.id or patient.linked_user_id == user.id
    )


@router.get("/patients/{patient_id}", response_model=ConsentResponse)
async def read_patient_consent(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConsentResponse:
    patient = await require_patient_scope(db, current_user, patient_id)
    consent = await db.scalar(
        select(PatientConsent).where(PatientConsent.patient_id == patient_id)
    )
    if consent is None:
        return ConsentResponse(
            patient_id=patient_id,
            ai_processing_allowed=False,
            cross_hospital_allowed=False,
        )
    return ConsentResponse(
        patient_id=patient_id,
        ai_processing_allowed=consent.ai_processing_allowed,
        cross_hospital_allowed=consent.cross_hospital_allowed,
        granted_by_user_id=consent.granted_by_user_id,
        updated_at=consent.updated_at,
    )


@router.put("/patients/{patient_id}", response_model=ConsentResponse)
async def update_patient_consent(
    patient_id: UUID,
    payload: ConsentUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConsentResponse:
    patient = await require_patient_scope(db, current_user, patient_id)
    if not _is_patient_owner(current_user, patient):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the patient can grant or revoke these permissions.",
        )

    consent = await db.scalar(
        select(PatientConsent).where(PatientConsent.patient_id == patient_id)
    )
    now = datetime.now(timezone.utc)
    if consent is None:
        consent = PatientConsent(
            id=uuid4(),
            patient_id=patient_id,
            granted_by_user_id=current_user.id,
            ai_processing_allowed=payload.ai_processing_allowed,
            cross_hospital_allowed=payload.cross_hospital_allowed,
            created_at=now,
            updated_at=now,
        )
        db.add(consent)
    else:
        consent.granted_by_user_id = current_user.id
        consent.ai_processing_allowed = payload.ai_processing_allowed
        consent.cross_hospital_allowed = payload.cross_hospital_allowed
        consent.updated_at = now
    await db.commit()
    await db.refresh(consent)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="update",
        resource_type="consent",
        resource_id=consent.id,
    )
    return ConsentResponse(
        patient_id=patient_id,
        ai_processing_allowed=consent.ai_processing_allowed,
        cross_hospital_allowed=consent.cross_hospital_allowed,
        granted_by_user_id=consent.granted_by_user_id,
        updated_at=consent.updated_at,
    )
