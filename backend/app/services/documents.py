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

    @staticmethod
    def _looks_like_pdf_internals(text: str) -> bool:
        sample = (text or "").strip()[:5000].lower()
        markers = ("%pdf-", "endobj", "endstream", "/basefont", "/subtype /type")
        return not sample or sum(marker in sample for marker in markers) >= 2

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
            extracted_text = (self.ocr_service.extract_text(stored_path) or "").strip()
            # Reject raw PDF internals and empty extraction. Never report a binary
            # PDF as processed merely because the upload itself succeeded.
            if not extracted_text or self._looks_like_pdf_internals(extracted_text):
                document.ocr_text = None
                document.ocr_engine = getattr(self.ocr_service, "last_engine", "none") or "none"
                document.processing_status = "failed"
                await db.commit()
                await db.refresh(document)
                logger.warning(
                    "Document uploaded but text extraction failed document_id=%s engine=%s",
                    document.id, document.ocr_engine,
                )
                return document

            document.ocr_text = extracted_text
            document.ocr_engine = getattr(self.ocr_service, "last_engine", "ocr") or "ocr"
            await db.flush()
            intake_result = await self.visit_intake_service.ingest(
                db=db,
                patient_id=patient_id,
                raw_text=extracted_text,
                modality="ocr",
                document_id=document.id,
                existing_visit_id=visit_id,
                document_type=document.document_type,
            )
            document.visit_id = intake_result.visit_id
            document.extracted_entities = intake_result.entities

            chunks = chunk_text(extracted_text, chunk_size=4, overlap=1)
            if chunks:
                vectors = self.embedding_service.embed_documents(chunks)
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                    db.add(
                        Embedding(
                            document_id=document.id,
                            patient_id=patient_id,
                            chunk_number=index,
                            vector_id=f"mysql-{uuid4()}",
                            chunk_text=chunk,
                            chunk_metadata={
                                "document_id": str(document.id),
                                "patient_id": str(patient_id),
                                "visit_id": str(intake_result.visit_id) if intake_result.visit_id else None,
                                "file_name": uploaded_file.filename,
                                "document_type": document.document_type,
                                "embedding_vector": vector,
                            },
                        )
                    )
                await db.flush()

                # Qdrant is an optimization; SQL embeddings remain available as
                # a retrieval fallback if Qdrant is offline or misconfigured.
                try:
                    from app.services.vector_store import VectorStoreService
                    vs = VectorStoreService()
                    vs.delete_document(document_id=document.id)
                    vs.add_documents(documents=[
                        {
                            "id": str(uuid4()),
                            "document_id": str(document.id),
                            "patient_id": str(patient_id),
                            "text": chunk,
                            "chunk_index": index,
                            "file_name": uploaded_file.filename,
                            "document_type": document.document_type,
                        }
                        for index, chunk in enumerate(chunks)
                    ])
                except Exception as vector_exc:
                    logger.warning(
                        "Qdrant indexing unavailable document_id=%s error_type=%s",
                        document.id, type(vector_exc).__name__,
                    )

            document.processing_status = (
                "processed" if intake_result.extraction_status == "complete" and chunks else "failed"
            )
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
        """Index only documents that do not already have SQL chunks."""
        document_result = await db.execute(
            select(Document)
            .where(Document.patient_id == patient_id)
            .order_by(Document.created_at.asc())
        )
        documents = document_result.scalars().all()
        indexed_documents = 0
        indexed_chunks = 0
        vector_docs: list[dict[str, object]] = []

        for document in documents:
            text = (document.ocr_text or "").strip()
            if not text or self._looks_like_pdf_internals(text):
                continue
            existing_result = await db.execute(
                select(Embedding.id).where(Embedding.document_id == document.id).limit(1)
            )
            if existing_result.scalar_one_or_none() is not None:
                continue

            chunks = chunk_text(text, chunk_size=4, overlap=1)
            if not chunks:
                continue
            vectors = self.embedding_service.embed_documents(chunks)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                db.add(
                    Embedding(
                        document_id=document.id,
                        patient_id=patient_id,
                        chunk_number=index,
                        vector_id=f"mysql-{uuid4()}",
                        chunk_text=chunk,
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
                vector_docs.append({
                    "id": str(uuid4()),
                    "document_id": str(document.id),
                    "patient_id": str(patient_id),
                    "text": chunk,
                    "chunk_index": index,
                    "file_name": document.original_filename,
                    "document_type": document.document_type,
                })
                indexed_chunks += 1
            indexed_documents += 1

        await db.commit()
        if vector_docs:
            try:
                from app.services.vector_store import VectorStoreService
                VectorStoreService().add_documents(documents=vector_docs)
            except Exception as vector_exc:
                logger.warning(
                    "Qdrant bulk indexing unavailable patient_id=%s error_type=%s",
                    patient_id, type(vector_exc).__name__,
                )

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

        text = (document.ocr_text or "").strip()
        if not text or self._looks_like_pdf_internals(text):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Document has no valid extracted text. Reprocess the original file first.",
            )

        chunks = chunk_text(text, chunk_size=4, overlap=1)
        if not chunks:
            raise HTTPException(status_code=422, detail="No usable text chunks were extracted")

        try:
            existing = await db.execute(select(Embedding).where(Embedding.document_id == document.id))
            for row in existing.scalars().all():
                await db.delete(row)

            vectors = self.embedding_service.embed_documents(chunks)
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
                db.add(Embedding(
                    document_id=document.id,
                    patient_id=document.patient_id,
                    chunk_number=index,
                    vector_id=f"mysql-{uuid4()}",
                    chunk_text=chunk,
                    chunk_metadata={
                        "document_id": str(document.id),
                        "patient_id": str(document.patient_id),
                        "visit_id": str(document.visit_id) if document.visit_id else None,
                        "file_name": document.original_filename,
                        "document_type": document.document_type,
                        "embedding_vector": vector,
                    },
                ))
            await db.flush()

            try:
                from app.services.vector_store import VectorStoreService
                vs = VectorStoreService()
                vs.delete_document(document_id=document.id)
                vs.add_documents(documents=[
                    {
                        "id": str(uuid4()),
                        "document_id": str(document.id),
                        "patient_id": str(document.patient_id),
                        "text": chunk,
                        "chunk_index": index,
                        "file_name": document.original_filename,
                        "document_type": document.document_type,
                    }
                    for index, chunk in enumerate(chunks)
                ])
            except Exception as vector_exc:
                logger.warning(
                    "Qdrant indexing unavailable document_id=%s error_type=%s",
                    document.id, type(vector_exc).__name__,
                )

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

    async def reprocess_document(self, *, db: AsyncSession, document_id: UUID) -> Document:
        """Re-extract and re-index an existing stored file without duplicating visits."""
        document = await db.get(Document, document_id)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        if not document.file_url:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file path is missing")

        stored_path = Path(document.file_url).resolve()
        storage_root = Path(self.storage_backend.root).resolve()
        try:
            stored_path.relative_to(storage_root)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Stored file path is outside storage root") from exc
        if not stored_path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file is missing")

        text = (self.ocr_service.extract_text(stored_path) or "").strip()
        if not text or self._looks_like_pdf_internals(text):
            document.ocr_text = None
            document.ocr_engine = getattr(self.ocr_service, "last_engine", "none") or "none"
            document.processing_status = "failed"
            await db.commit()
            await db.refresh(document)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Text extraction failed. For scanned PDFs, install the PDF/OCR dependencies and retry.",
            )

        document.ocr_text = text
        document.ocr_engine = getattr(self.ocr_service, "last_engine", "ocr") or "ocr"
        chunks = chunk_text(text, chunk_size=4, overlap=1)
        if not chunks:
            document.processing_status = "failed"
            await db.commit()
            raise HTTPException(status_code=422, detail="No usable text chunks were extracted")

        # Replace only this document's SQL chunks to avoid duplicates.
        existing = await db.execute(select(Embedding).where(Embedding.document_id == document.id))
        for row in existing.scalars().all():
            await db.delete(row)

        vectors = self.embedding_service.embed_documents(chunks)
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
            db.add(Embedding(
                document_id=document.id,
                patient_id=document.patient_id,
                chunk_number=index,
                vector_id=f"mysql-{uuid4()}",
                chunk_text=chunk,
                chunk_metadata={
                    "document_id": str(document.id),
                    "patient_id": str(document.patient_id),
                    "visit_id": str(document.visit_id) if document.visit_id else None,
                    "file_name": document.original_filename,
                    "document_type": document.document_type,
                    "embedding_vector": vector,
                },
            ))

        try:
            from app.services.vector_store import VectorStoreService
            vector_store = VectorStoreService()
            vector_store.delete_document(document_id=document.id)
            vector_store.add_documents(documents=[
                {
                    "id": str(uuid4()),
                    "document_id": str(document.id),
                    "patient_id": str(document.patient_id),
                    "text": chunk,
                    "chunk_index": index,
                    "file_name": document.original_filename,
                    "document_type": document.document_type,
                }
                for index, chunk in enumerate(chunks)
            ])
        except Exception as vector_exc:
            logger.warning(
                "Qdrant reindex unavailable document_id=%s error_type=%s",
                document.id, type(vector_exc).__name__,
            )

        document.processing_status = "processed"
        await db.commit()
        await db.refresh(document)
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
