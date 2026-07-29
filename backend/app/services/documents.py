from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings.service import BGEEmbeddingService
from app.ai.ocr.service import PaddleOCRService
from app.models import Document
from app.schemas import DocumentCreate
from app.services.extraction import MedicalExtractionService
from app.storage.local_storage import LocalStorageBackend

try:
    from app.services.extraction import MedicalExtractionService
except ImportError:  # pragma: no cover - fallback for import safety
    MedicalExtractionService = None


ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "text/plain",
}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024


class DocumentUploadService:
    def __init__(
        self,
        storage_backend: LocalStorageBackend | None = None,
        ocr_service: PaddleOCRService | None = None,
        extraction_service: MedicalExtractionService | None = None,
    ) -> None:
        self.storage_backend = storage_backend or LocalStorageBackend()
        self.ocr_service = ocr_service or PaddleOCRService()
        self.extraction_service = extraction_service
        if self.extraction_service is None:
            self.extraction_service = MedicalExtractionService()
        self.embedding_service = BGEEmbeddingService()

    async def upload_document(
        self,
        *,
        db: AsyncSession,
        uploaded_file: UploadFile,
        patient_id: UUID,
        uploaded_by_user_id: UUID,
        visit_id: UUID | None = None,
        document_type: str | None = None,
    ) -> Document:
        if uploaded_file.filename is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required")

        file_bytes = await uploaded_file.read()
        if not file_bytes:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is empty")
        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File exceeds 10MB limit")

        mime_type = uploaded_file.content_type or mimetypes.guess_type(uploaded_file.filename)[0] or "application/octet-stream"
        if mime_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File type is not supported")

        file_key = self._build_storage_key(uploaded_file.filename, file_bytes)
        stored_path = await self.storage_backend.save(file_bytes, file_key)

        payload = DocumentCreate(
            patient_id=patient_id,
            visit_id=visit_id,
            uploaded_by_user_id=uploaded_by_user_id,
            document_type=document_type or "uploaded",
            file_url=stored_path,
            original_filename=uploaded_file.filename,
            mime_type=mime_type,
            processing_status="uploaded",
        )

        document = Document(**payload.model_dump())
        db.add(document)
        await db.commit()
        await db.refresh(document)

        try:
            extracted_text = self.ocr_service.extract_text(stored_path)
            document.ocr_text = extracted_text
            document.ocr_engine = "paddleocr"

            extraction_result = await self.extraction_service.extract_and_store(
                db=db,
                document_id=document.id,
                patient_id=patient_id,
                text=extracted_text,
            )
            await self.embedding_service.generate_and_store(
                db=db,
                document_id=document.id,
                patient_id=patient_id,
                text=extracted_text,
            )
            document.extracted_entities = extraction_result["entities"]
            document.processing_status = "processed"
            await db.commit()
            await db.refresh(document)
        except Exception:
            document.processing_status = "failed"
            await db.commit()
            await db.refresh(document)

        return document

    def _build_storage_key(self, filename: str, file_bytes: bytes) -> str:
        digest = hashlib.sha256(file_bytes).hexdigest()[:16]
        suffix = Path(filename).suffix.lower()
        return f"documents/{uuid4()}-{digest}{suffix}"
