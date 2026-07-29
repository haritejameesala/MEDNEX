from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.reports.service import ReportExplanationService
from app.core.database import get_db

router = APIRouter(prefix="/reports", tags=["reports"])
report_service = ReportExplanationService()


@router.get("/patients/{patient_id}/explain")
async def explain_report(
    patient_id: UUID,
    report_type: str = Query(..., description="lab, prescription, blood, or discharge"),
    document_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await report_service.explain_report(
        db=db,
        patient_id=patient_id,
        report_type=report_type,
        document_id=document_id,
    )
