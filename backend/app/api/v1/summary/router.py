from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.summary.service import ClinicalSummaryService
from app.core.database import get_db

router = APIRouter(prefix="/summary", tags=["summary"])
summary_service = ClinicalSummaryService()


@router.get("/patients/{patient_id}/doctor")
async def get_doctor_summary(patient_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    return await summary_service.build_doctor_summary(db=db, patient_id=patient_id)


@router.get("/patients/{patient_id}/patient")
async def get_patient_summary(patient_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    return await summary_service.build_patient_summary(db=db, patient_id=patient_id)
