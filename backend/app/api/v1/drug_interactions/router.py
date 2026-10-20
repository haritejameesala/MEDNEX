from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.drug_interactions.service import DrugInteractionService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.services.access import require_ai_processing_consent, require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/drug-interactions", tags=["drug-interactions"])
drug_interaction_service = DrugInteractionService()


@router.get("/patients/{patient_id}")
async def get_drug_interactions(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await drug_interaction_service.analyze(db=db, patient_id=patient_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="drug_interaction",
        resource_id=patient_id,
    )
    return result
