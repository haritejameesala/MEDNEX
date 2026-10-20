from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.reports.service import ReportExplanationService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.services.access import require_ai_processing_consent, require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/reports", tags=["reports"])
report_service = ReportExplanationService()


@router.get("/patients/{patient_id}/explain")
async def explain_report(
    patient_id: UUID,
    report_type: str = Query(..., description="lab, prescription, blood, or discharge"),
    document_id: UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await report_service.explain_report(
        db=db,
        patient_id=patient_id,
        report_type=report_type,
        document_id=document_id,
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="report",
        resource_id=document_id or patient_id,
    )
    return result
