from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.service import RAGService
from app.core.database import get_db

router = APIRouter(prefix="/rag", tags=["rag"])
rag_service = RAGService()


@router.post("/patients/{patient_id}/ask")
async def ask_patient_question(
    patient_id: UUID,
    question: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await rag_service.answer_question(db=db, patient_id=patient_id, question=question)
