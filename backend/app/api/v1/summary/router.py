from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.summary.service import ClinicalSummaryService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.services.access import require_ai_processing_consent, require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/summary", tags=["summary"])
summary_service = ClinicalSummaryService()


@router.get("/patients/{patient_id}/doctor")
async def get_doctor_summary(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await summary_service.build_doctor_summary(db=db, patient_id=patient_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="summary",
        resource_id=patient_id,
    )
    return result


@router.get("/patients/{patient_id}/patient")
async def get_patient_summary(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await summary_service.build_patient_summary(db=db, patient_id=patient_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="summary",
        resource_id=patient_id,
    )
    return result
