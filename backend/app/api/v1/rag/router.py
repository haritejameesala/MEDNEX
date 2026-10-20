from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.service import RAGService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas.medical import ClinicalQuestionRequest, RagQueryRequest
from app.services.access import require_ai_processing_consent, require_document_scope, require_patient_scope
from app.services.audit import record_audit
from app.services.documents import DocumentUploadService
from app.services.vector_store import VectorStoreError, VectorStoreService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rag", tags=["rag"])
rag_service = RAGService()
vector_store_service = VectorStoreService()
GENERIC_RAG_ERROR = "Request failed"


@router.post("/patients/{patient_id}/ask")
async def ask_patient_question(
    patient_id: UUID,
    payload: ClinicalQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    result = await rag_service.answer_question(
        db=db, patient_id=patient_id, question=payload.question
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="rag",
        resource_id=patient_id,
    )
    return result


@router.post("/index/{document_id}")
async def index_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_document_scope(db, current_user, document_id)
    try:
        service = DocumentUploadService()
        await service.index_existing_document(db=db, document_id=document_id)
        return {"document_id": str(document_id), "status": "indexed", "message": "Document indexed successfully"}
    except HTTPException:
        raise
    except Exception:
        logger.info("RAG index failed document_id=%s", document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=GENERIC_RAG_ERROR,
        )


@router.post("/query")
async def query_rag(
    payload: RagQueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_patient_scope(db, current_user, payload.patient_id)
    await require_ai_processing_consent(db, payload.patient_id, current_user)
    try:
        result = {
            "patient_id": str(payload.patient_id),
            "question": payload.question,
            "chunks": rag_service.retrieve_qdrant_chunks(
                patient_id=payload.patient_id,
                query=payload.question,
                limit=payload.limit,
            ),
        }
    except VectorStoreError:
        logger.info("Vector search failed patient_id=%s", payload.patient_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=GENERIC_RAG_ERROR,
        )
    await record_audit(
        db,
        user=current_user,
        patient_id=payload.patient_id,
        action="read",
        resource_type="rag",
        resource_id=payload.patient_id,
    )
    return result


@router.delete("/document/{document_id}")
async def delete_document_vectors(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    document = await require_document_scope(db, current_user, document_id)
    try:
        vector_store_service.delete_document(document_id=document_id)
    except VectorStoreError:
        logger.info("Vector delete failed document_id=%s", document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=GENERIC_RAG_ERROR,
        )
    await record_audit(
        db,
        user=current_user,
        patient_id=document.patient_id,
        action="delete",
        resource_type="rag",
        resource_id=document_id,
    )
    return {"document_id": str(document_id), "status": "deleted"}


@router.delete("/patient/{patient_id}")
async def delete_patient_vectors(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_patient_scope(db, current_user, patient_id)
    try:
        vector_store_service.delete_patient_documents(patient_id=patient_id)
    except VectorStoreError:
        logger.info("Vector delete failed patient_id=%s", patient_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=GENERIC_RAG_ERROR,
        )
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="delete",
        resource_type="rag",
        resource_id=patient_id,
    )
    return {"patient_id": str(patient_id), "status": "deleted"}


@router.get("/status")
async def rag_status(_current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {"status": "ready", "collection": "mednex_documents"}
