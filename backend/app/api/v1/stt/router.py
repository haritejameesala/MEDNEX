"""Local STT HTTP API. Kept separate from ChatService the same way OCR is."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.stt.exceptions import STTError
from app.ai.stt.pipeline import public_stt_error, transcribe_request
from app.ai.stt.service import audio_suffix
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import User
from app.schemas import VisitIntakeResponse
from app.services.access import require_ai_processing_consent, require_patient_scope
from app.services.audit import record_audit
from app.services.visit_intake import VisitIntakeService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/stt", tags=["stt"])


@router.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    patient_id: UUID | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if patient_id is not None:
        await require_patient_scope(db, current_user, patient_id)
        await require_ai_processing_consent(db, patient_id, current_user)

    request_id = str(uuid4())
    audio_bytes = await file.read()
    suffix = audio_suffix(file.filename, file.content_type)
    logger.info(
        "STT request received request_id=%s audio_bytes=%s",
        request_id,
        len(audio_bytes),
    )

    try:
        text = await transcribe_request(
            audio_bytes=audio_bytes,
            request_id=request_id,
            suffix=suffix,
            patient_id=patient_id,
            db=db,
        )
    except STTError as exc:
        status_code, detail = public_stt_error(exc)
        raise HTTPException(status_code=status_code, detail=detail) from exc

    return {"text": text}


@router.post("/visits", response_model=VisitIntakeResponse, status_code=201)
async def transcribe_and_record_visit(
    file: UploadFile = File(...),
    patient_id: UUID = Form(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VisitIntakeResponse:
    """Transcribe locally, then write the same structured visit as OCR intake."""
    await require_patient_scope(db, current_user, patient_id)
    await require_ai_processing_consent(db, patient_id, current_user)
    request_id = str(uuid4())
    audio_bytes = await file.read()
    suffix = audio_suffix(file.filename, file.content_type)
    logger.info(
        "STT visit request received request_id=%s audio_bytes=%s",
        request_id,
        len(audio_bytes),
    )

    try:
        result = await VisitIntakeService().ingest_voice_audio(
            db=db,
            patient_id=patient_id,
            audio_bytes=audio_bytes,
            request_id=request_id,
            suffix=suffix,
            content_type=file.content_type,
            uploaded_by_user_id=current_user.id,
        )
    except STTError as exc:
        status_code, detail = public_stt_error(exc)
        raise HTTPException(status_code=status_code, detail=detail) from exc

    await record_audit(
        db,
        user=current_user,
        patient_id=result.patient_id,
        action="create",
        resource_type="visit",
        resource_id=result.visit_id,
        intake_modality=result.intake_modality,
    )
    return VisitIntakeResponse.model_validate(result.as_response())
