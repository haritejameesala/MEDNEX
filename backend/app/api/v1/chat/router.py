from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chat.service import ChatService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.medical import ClinicalQuestionRequest
from app.services.access import require_ai_processing_consent, require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/chat", tags=["chat"])
chat_service = ChatService()


@router.post("/patients/{patient_id}")
async def chat_with_patient(
    patient_id: UUID,
    payload: ClinicalQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await chat_service.send_message(
        db=db,
        patient_id=patient_id,
        user_id=current_user.id,
        question=payload.question,
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="create",
        resource_type="chat",
        resource_id=patient_id,
    )
    return result
