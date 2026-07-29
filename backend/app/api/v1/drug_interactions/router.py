from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.drug_interactions.service import DrugInteractionService
from app.core.database import get_db

router = APIRouter(prefix="/drug-interactions", tags=["drug-interactions"])
drug_interaction_service = DrugInteractionService()


@router.get("/patients/{patient_id}")
async def get_drug_interactions(patient_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    return await drug_interaction_service.analyze(db=db, patient_id=patient_id)
