from __future__ import annotations

import hashlib
import logging
import mimetypes
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ocr.service import PaddleOCRService
from app.core.chunking import chunk_text
from app.core.embeddings import EmbeddingService
from app.core.exceptions import DocumentProcessingException
from app.models import Document, Embedding
from app.schemas import DocumentCreate
from app.services.visit_intake import VisitIntakeResult, VisitIntakeService
from app.storage.local_storage import LocalStorageBackend


logger = logging.getLogger(__name__)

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
        visit_intake_service: VisitIntakeService | None = None,
    ) -> None:
        self.storage_backend = storage_backend or LocalStorageBackend()
        self.ocr_service = ocr_service or PaddleOCRService()
        self.visit_intake_service = visit_intake_service or VisitIntakeService()
        self.embedding_service = EmbeddingService

    async def upload_document(
        self,
        *,
        db: AsyncSession,
        uploaded_file: UploadFile,
        patient_id: UUID,
        uploaded_by_user_id: UUID,
        hospital_id: UUID | None = None,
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

        storage_key = self._build_storage_key(uploaded_file.filename, file_bytes)
        stored_path = await self.storage_backend.save(file_bytes, storage_key)

        payload = DocumentCreate(
            patient_id=patient_id,
            hospital_id=hospital_id,
            visit_id=visit_id,
            uploaded_by_user_id=uploaded_by_user_id,
            document_type=document_type or "uploaded",
            file_url=stored_path,
            original_filename=uploaded_file.filename,
            mime_type=mime_type,
            processing_status="uploaded",
        )

        document = Document(**payload.model_dump(), file_data=None)
        db.add(document)
        await db.commit()
        await db.refresh(document)

        try:
            extracted_text = self.ocr_service.extract_text(stored_path)
            document.ocr_text = extracted_text or None
            document.ocr_engine = getattr(self.ocr_service, "last_engine", "ocr") or "ocr"
            await db.flush()
            intake_result = await self.visit_intake_service.ingest(
                db=db,
                patient_id=patient_id,
                raw_text=extracted_text or "",
                modality="ocr",
                document_id=document.id,
                existing_visit_id=visit_id,
                document_type=document.document_type,
            )
            document.visit_id = intake_result.visit_id
            document.extracted_entities = intake_result.entities
            document.processing_status = (
                "processed" if intake_result.extraction_status == "complete" else "failed"
            )

            if extracted_text and extracted_text.strip():
                chunks = chunk_text(extracted_text, chunk_size=1, overlap=0)
                if chunks:
                    vectors = self.embedding_service.embed_documents(chunks)
                    for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                        db.add(
                            Embedding(
                                document_id=document.id,
                                patient_id=patient_id,
                                chunk_number=index,
                                chunk_text=chunk,
                                vector_id=f"mysql-{uuid4()}",
                                chunk_metadata={
                                    "document_id": str(document.id),
                                    "patient_id": str(patient_id),
                                    "visit_id": str(intake_result.visit_id),
                                    "file_name": uploaded_file.filename,
                                    "document_type": document.document_type,
                                    "embedding_vector": vector,
                                },
                            )
                        )
                    await db.commit()

                    try:
                        from app.services.vector_store import VectorStoreService
                        vs = VectorStoreService()
                        vs.add_documents(documents=[
                            {
                                "id": str(uuid4()),
                                "document_id": str(document.id),
                                "patient_id": str(patient_id),
                                "text": chunk,
                                "chunk_index": index,
                            }
                            for index, chunk in enumerate(chunks)
                        ])
                    except Exception:
                        logger.debug("Optional Qdrant vector indexing skipped/failed for document %s", document.id)

            await db.commit()
            await db.refresh(document)
        except DocumentProcessingException as exc:
            logger.exception("Document processing failed for document %s", document.id)
            document.processing_status = "failed"
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Document processing failed",
            ) from exc
        except Exception as exc:
            logger.exception("Unexpected document processing error for document %s", document.id)
            document.processing_status = "failed"
            await db.commit()
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Document processing failed") from exc

        return document

    async def index_patient_documents(self, *, db: AsyncSession, patient_id: UUID) -> dict[str, object]:
        document_result = await db.execute(
            select(Document)
            .where(Document.patient_id == patient_id)
            .order_by(Document.created_at.asc())
        )
        documents = document_result.scalars().all()

        indexed_documents = 0
        indexed_chunks = 0

        for document in documents:
            if not document.ocr_text or not document.ocr_text.strip():
                continue

            chunks = chunk_text(document.ocr_text, chunk_size=1, overlap=0)
            if not chunks:
                continue

            vectors = self.embedding_service.embed_documents(chunks)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                db.add(
                    Embedding(
                        document_id=document.id,
                        patient_id=patient_id,
                        chunk_number=index,
                        chunk_text=chunk,
                        vector_id=f"mysql-{uuid4()}",
                        chunk_metadata={
                            "document_id": str(document.id),
                            "patient_id": str(patient_id),
                            "visit_id": str(document.visit_id) if document.visit_id else None,
                            "file_name": document.original_filename,
                            "document_type": document.document_type,
                            "embedding_vector": vector,
                        },
                    )
                )
                indexed_chunks += 1

            indexed_documents += 1

        await db.commit()
        try:
            from app.services.vector_store import VectorStoreService
            vs = VectorStoreService()
            vs_docs = []
            for doc in documents:
                if not doc.ocr_text or not doc.ocr_text.strip():
                    continue
                c_list = chunk_text(doc.ocr_text, chunk_size=1, overlap=0)
                for idx, c in enumerate(c_list):
                    vs_docs.append({
                        "id": str(uuid4()),
                        "document_id": str(doc.id),
                        "patient_id": str(patient_id),
                        "text": c,
                        "chunk_index": idx,
                    })
            if vs_docs:
                vs.add_documents(documents=vs_docs)
        except Exception:
            logger.debug("Optional Qdrant bulk indexing skipped/failed")

        return {
            "patient_id": str(patient_id),
            "indexed_documents": indexed_documents,
            "indexed_chunks": indexed_chunks,
            "stored": True,
        }

    async def index_existing_document(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
    ) -> Document:
        document = await db.get(Document, document_id)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        if not document.ocr_text or not document.ocr_text.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Document has no OCR text to index")

        chunks = chunk_text(document.ocr_text, chunk_size=4, overlap=1)
        if not chunks:
            return document

        try:
            vectors = self.embedding_service.embed_documents(chunks)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                db.add(
                    Embedding(
                        document_id=document.id,
                        patient_id=document.patient_id,
                        chunk_number=index,
                        chunk_text=chunk,
                        vector_id=f"mysql-{uuid4()}",
                        chunk_metadata={
                            "document_id": str(document.id),
                            "patient_id": str(document.patient_id),
                            "visit_id": str(document.visit_id) if document.visit_id else None,
                            "file_name": document.original_filename,
                            "document_type": document.document_type,
                            "embedding_vector": vector,
                        },
                    )
                )
            await db.commit()

            try:
                from app.services.vector_store import VectorStoreService
                vs = VectorStoreService()
                vs.add_documents(documents=[
                    {
                        "id": str(uuid4()),
                        "document_id": str(document.id),
                        "patient_id": str(document.patient_id),
                        "text": chunk,
                        "chunk_index": index,
                    }
                    for index, chunk in enumerate(chunks)
                ])
            except Exception:
                logger.debug("Optional Qdrant indexing skipped/failed for document %s", document.id)

            document.processing_status = "processed"
            await db.commit()
            await db.refresh(document)
        except Exception as exc:
            logger.exception("Failed to index existing document %s", document.id)
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Document indexing failed",
            ) from exc

        return document

    async def ingest_unlinked_document(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        actor_user_id: UUID | None = None,
    ) -> VisitIntakeResult:
        """Run visit intake from stored OCR when the document has no linked visit.

        Does not copy or rewrite ``file_data`` blobs.
        """
        document = await db.get(Document, document_id)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        if document.visit_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Document already linked to a visit",
            )
        ocr_text = (document.ocr_text or "").strip()
        if not ocr_text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Document has no OCR text",
            )

        logger.info(
            "Document intake started document_id=%s user_id=%s",
            document_id,
            actor_user_id,
        )
        result = await self.visit_intake_service.ingest(
            db=db,
            patient_id=document.patient_id,
            raw_text=ocr_text,
            modality="ocr",
            document_id=document.id,
            document_type=document.document_type,
        )
        document.visit_id = result.visit_id
        document.extracted_entities = result.entities
        document.processing_status = (
            "processed" if result.extraction_status == "complete" else "failed"
        )
        await db.commit()
        await db.refresh(document)
        return result

    def _build_storage_key(self, filename: str, file_bytes: bytes) -> str:
        digest = hashlib.sha256(file_bytes).hexdigest()[:16]
        suffix = Path(filename).suffix.lower()
        return f"documents/{uuid4()}-{digest}{suffix}"
