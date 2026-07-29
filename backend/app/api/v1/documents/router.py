from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Document
from app.schemas import DocumentResponse
from app.services.documents import DocumentUploadService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    patient_id: UUID = Form(...),
    uploaded_by_user_id: UUID = Form(...),
    visit_id: UUID | None = Form(default=None),
    document_type: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
) -> Document:
    service = DocumentUploadService()
    return await service.upload_document(
        db=db,
        uploaded_file=file,
        patient_id=patient_id,
        uploaded_by_user_id=uploaded_by_user_id,
        visit_id=visit_id,
        document_type=document_type,
    )
