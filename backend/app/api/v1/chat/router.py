from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chat.service import ChatService
from app.core.database import get_db

router = APIRouter(prefix="/chat", tags=["chat"])
chat_service = ChatService()


@router.post("/patients/{patient_id}")
async def chat_with_patient(
    patient_id: UUID,
    user_id: UUID,
    question: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await chat_service.send_message(
        db=db,
        patient_id=patient_id,
        user_id=user_id,
        question=question,
    )
