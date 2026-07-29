from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.xray.service import ChestXrayAnalysisService
from app.core.database import get_db

router = APIRouter(prefix="/xray", tags=["xray"])
xray_service = ChestXrayAnalysisService()


@router.post("/patients/{patient_id}/analyze")
async def analyze_xray(
    patient_id: UUID,
    document_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> dict:
    upload_dir = Path("/tmp/healthos_xray")
    upload_dir.mkdir(parents=True, exist_ok=True)
    destination = upload_dir / file.filename
    with destination.open("wb") as handle:
        handle.write(await file.read())

    return await xray_service.analyze_and_store(
        db=db,
        document_id=document_id,
        patient_id=patient_id,
        image_path=str(destination),
    )
