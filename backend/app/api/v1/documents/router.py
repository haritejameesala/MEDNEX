from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.config import settings
from app.models import Document, User, Visit
from app.schemas import DocumentResponse, VisitIntakeResponse
from app.services.access import require_ai_processing_consent, require_document_scope, require_patient_scope
from app.services.audit import record_audit
from app.services.documents import DocumentUploadService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/me", response_model=list[DocumentResponse])
async def list_my_unified_documents(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[Document]:
    if (current_user.role or "").lower() != "patient":
        raise HTTPException(status_code=403, detail="Patient account required")
    from app.models import Patient
    patient_ids_result = await db.execute(select(Patient.id).where(or_(Patient.owner_user_id == current_user.id, Patient.linked_user_id == current_user.id)))
    patient_ids = list(patient_ids_result.scalars().all())
    if not patient_ids:
        return []
    result = await db.execute(select(Document).where(Document.patient_id.in_(patient_ids)).order_by(Document.created_at.desc()).limit(500))
    documents = list(result.scalars().all())
    for doc in documents:
        await record_audit(db, user=current_user, patient_id=doc.patient_id, action="read", resource_type="document", resource_id=doc.id)
    return documents


@router.get("/patients/{patient_id}", response_model=list[DocumentResponse])
async def list_patient_documents(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Document]:
    await require_patient_scope(db, current_user, patient_id)
    stmt = select(Document).where(Document.patient_id == patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin", "doctor"} and current_user.hospital_id is not None:
        from sqlalchemy import or_
        from app.models import Visit
        local_visit_ids = select(Visit.id).where(Visit.hospital_id == current_user.hospital_id)
        stmt = stmt.where(or_(Document.hospital_id == current_user.hospital_id, Document.visit_id.in_(local_visit_ids)))
    result = await db.execute(stmt.order_by(Document.created_at.desc()))
    return list(result.scalars().all())


@router.get("/{document_id}/download")
async def download_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    document = await require_document_scope(db, current_user, document_id)
    await record_audit(db, user=current_user, patient_id=document.patient_id, action="download", resource_type="document", resource_id=document.id)
    if not document.file_url:
        raise HTTPException(status_code=404, detail="Document file is not available")
    file_path = Path(document.file_url).resolve()
    storage_root = Path(settings.local_storage_root).resolve()
    try:
        file_path.relative_to(storage_root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Document file is not available") from exc
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document file is not available")
    return FileResponse(
        path=file_path,
        filename=document.original_filename or file_path.name,
        media_type=document.mime_type or "application/octet-stream",
    )


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    patient_id: UUID = Form(...),
    visit_id: UUID | None = Form(default=None),
    document_type: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Document:
    await require_patient_scope(db, current_user, patient_id)
    if visit_id is not None:
        visit = await db.get(Visit, visit_id)
        if visit is None or visit.patient_id != patient_id:
            raise HTTPException(status_code=404, detail="Visit not found for this patient")
        if current_user.hospital_id is not None and (current_user.role or "").lower() in {"admin", "doctor"} and visit.hospital_id != current_user.hospital_id:
            raise HTTPException(status_code=403, detail="Visit belongs to another hospital")
    service = DocumentUploadService()
    document = await service.upload_document(
        db=db,
        uploaded_file=file,
        patient_id=patient_id,
        uploaded_by_user_id=current_user.id,
        hospital_id=current_user.hospital_id,
        visit_id=visit_id,
        document_type=document_type,
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=document.patient_id,
        action="create",
        resource_type="document",
        resource_id=document.id,
    )
    return document


@router.post("/{document_id}/reprocess", response_model=DocumentResponse)
async def reprocess_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Document:
    """Re-run text extraction and indexing for a previously uploaded document."""
    document = await require_document_scope(db, current_user, document_id)
    await require_ai_processing_consent(db, document.patient_id, current_user)
    service = DocumentUploadService()
    updated = await service.reprocess_document(db=db, document_id=document_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=updated.patient_id,
        action="update",
        resource_type="document",
        resource_id=updated.id,
    )
    return updated


@router.post("/patients/{patient_id}/index")
async def index_patient_documents(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    service = DocumentUploadService()
    return await service.index_patient_documents(db=db, patient_id=patient_id)


@router.post(
    "/{document_id}/intake",
    response_model=VisitIntakeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def intake_unlinked_document(
    document_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> VisitIntakeResponse:
    """Create a visit from stored OCR when the document is not yet linked to a visit."""
    document = await require_document_scope(db, current_user, document_id)
    await require_ai_processing_consent(db, document.patient_id, current_user)
    service = DocumentUploadService()
    result = await service.ingest_unlinked_document(
        db=db,
        document_id=document_id,
        actor_user_id=current_user.id,
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=document.patient_id,
        action="create",
        resource_type="visit",
        resource_id=result.visit_id,
        intake_modality=result.intake_modality,
    )
    return VisitIntakeResponse.model_validate(result.as_response())
