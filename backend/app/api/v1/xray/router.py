from __future__ import annotations

from pathlib import Path
from tempfile import gettempdir
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.xray.service import ChestXrayAnalysisService
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.services.access import require_ai_processing_consent, raise_forbidden, require_document_scope, require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/xray", tags=["xray"])
xray_service = ChestXrayAnalysisService()
_SAFE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".dcm"}


@router.post("/patients/{patient_id}/analyze")
async def analyze_xray(
    patient_id: UUID,
    document_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    document = await require_document_scope(db, current_user, document_id)
    if document.patient_id != patient_id:
        raise_forbidden()

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in _SAFE_IMAGE_SUFFIXES:
        suffix = ".img"
    upload_dir = Path(gettempdir()) / "MEDNEX_xray"
    upload_dir.mkdir(parents=True, exist_ok=True)
    destination = upload_dir / f"{uuid4().hex}{suffix}"
    try:
        with destination.open("wb") as handle:
            handle.write(await file.read())
        result = await xray_service.analyze_and_store(
            db=db,
            document_id=document_id,
            patient_id=patient_id,
            image_path=str(destination),
        )
    finally:
        destination.unlink(missing_ok=True)

    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="create",
        resource_type="imaging",
        resource_id=document_id,
    )
    return result
