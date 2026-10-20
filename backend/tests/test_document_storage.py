"""Document uploads persist bytes on disk, not in SQLite."""

from __future__ import annotations

import asyncio
from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from starlette.datastructures import Headers, UploadFile

from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
from app.models import Document, Patient, User
from app.services.documents import DocumentUploadService
from app.services.visit_intake import VisitIntakeService
from app.storage.local_storage import LocalStorageBackend

PDF_BYTES = b"%PDF-1.4 synthetic-fixture"


class _FakeOCR:
    def extract_text(self, image_path: str | Path) -> str:
        path = Path(image_path)
        assert path.exists()
        return "Diagnosis: ConditionY"


def _run(coro):
    return asyncio.run(coro)


async def _session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(ensure_visit_intake_columns)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, factory


async def _seed_patient(session) -> tuple[User, Patient]:
    user = User(
        email="owner@example.com",
        password_hash="hash",
        full_name="Owner",
        role="patient",
    )
    session.add(user)
    await session.flush()
    patient = Patient(
        owner_user_id=user.id,
        full_name="Patient A",
        date_of_birth=date(1990, 1, 1),
        gender="female",
    )
    session.add(patient)
    await session.flush()
    return user, patient


def _upload_file() -> UploadFile:
    return UploadFile(
        file=BytesIO(PDF_BYTES),
        filename="labs.pdf",
        headers=Headers({"content-type": "application/pdf"}),
    )


def _extract_fn(_text: str) -> dict:
    return {
        "visit_type": "consultation",
        "visit_date": "2026-03-15",
        "reason": "follow-up",
        "notes": None,
        "doctor_name": None,
        "hospital_name": None,
        "diagnoses": [{"name": "ConditionY"}],
        "medications": [],
        "allergies": [],
        "lab_results": [],
    }


def test_upload_writes_under_storage_data_and_file_data_is_none(tmp_path, monkeypatch):
    storage_root = tmp_path / "storage_data"
    monkeypatch.setattr(
        "app.services.documents.EmbeddingService.embed_documents",
        lambda chunks: [[0.1, 0.2] for _ in chunks],
    )

    async def _run_upload() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            user, patient = await _seed_patient(session)
            await session.commit()
            service = DocumentUploadService(
                storage_backend=LocalStorageBackend(root=str(storage_root)),
                ocr_service=_FakeOCR(),
                visit_intake_service=VisitIntakeService(extract_fn=_extract_fn),
            )
            document = await service.upload_document(
                db=session,
                uploaded_file=_upload_file(),
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
            )
            stored = Path(document.file_url)
            assert document.file_data is None
            assert stored.exists()
            assert stored.read_bytes() == PDF_BYTES
            assert storage_root in stored.parents
            reloaded = await session.get(Document, document.id)
            assert reloaded is not None
            assert reloaded.file_data is None
        await engine.dispose()

    _run(_run_upload())


def test_ingest_unlinked_document_does_not_rewrite_existing_blob():
    old_blob = b"%PDF-old-blob"

    async def _run_ingest() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            user, patient = await _seed_patient(session)
            document = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://legacy",
                file_data=old_blob,
                original_filename="legacy.pdf",
                mime_type="application/pdf",
                ocr_text="Diagnosis: ConditionY",
                processing_status="uploaded",
            )
            session.add(document)
            await session.commit()
            await session.refresh(document)

            service = DocumentUploadService(
                visit_intake_service=VisitIntakeService(extract_fn=_extract_fn),
            )
            result = await service.ingest_unlinked_document(db=session, document_id=document.id)
            await session.refresh(document)
            assert result.visit_id is not None
            assert document.visit_id == result.visit_id
            assert document.file_data == old_blob
        await engine.dispose()

    _run(_run_ingest())


def test_ingest_unlinked_document_rejects_missing_ocr_and_existing_visit():
    async def _run_rejects() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            user, patient = await _seed_patient(session)
            empty = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://empty",
                file_data=None,
                original_filename="empty.pdf",
                mime_type="application/pdf",
                ocr_text=None,
                processing_status="uploaded",
            )
            linked = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://linked",
                file_data=None,
                original_filename="linked.pdf",
                mime_type="application/pdf",
                ocr_text="Diagnosis: ConditionY",
                processing_status="processed",
            )
            session.add_all([empty, linked])
            await session.flush()
            from app.models import Visit

            visit = Visit(
                patient_id=patient.id,
                visit_type="consultation",
                visit_date=date(2026, 3, 15),
                intake_modality="document",
            )
            session.add(visit)
            await session.flush()
            linked.visit_id = visit.id
            await session.commit()

            service = DocumentUploadService()
            with pytest.raises(HTTPException) as missing:
                await service.ingest_unlinked_document(db=session, document_id=uuid4())
            assert missing.value.status_code == 404

            with pytest.raises(HTTPException) as no_ocr:
                await service.ingest_unlinked_document(db=session, document_id=empty.id)
            assert no_ocr.value.status_code == 400

            with pytest.raises(HTTPException) as already:
                await service.ingest_unlinked_document(db=session, document_id=linked.id)
            assert already.value.status_code == 409
        await engine.dispose()

    _run(_run_rejects())


def test_ingest_unlinked_document_requires_ocr_text_not_file_bytes():
    """Backfill uses stored OCR; it does not copy legacy blobs to disk."""

    async def _run_no_ocr_blob() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            user, patient = await _seed_patient(session)
            document = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://blob-only",
                file_data=PDF_BYTES,
                original_filename="blob.pdf",
                mime_type="application/pdf",
                ocr_text="   ",
                processing_status="uploaded",
            )
            session.add(document)
            await session.commit()
            service = DocumentUploadService()
            with pytest.raises(HTTPException) as exc:
                await service.ingest_unlinked_document(db=session, document_id=document.id)
            assert exc.value.status_code == 400
            await session.refresh(document)
            assert document.file_data == PDF_BYTES
            assert document.visit_id is None
        await engine.dispose()

    _run(_run_no_ocr_blob())


def test_index_existing_document_hides_exception_detail(monkeypatch):
    async def _run_index() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            user, patient = await _seed_patient(session)
            document = Document(
                patient_id=patient.id,
                uploaded_by_user_id=user.id,
                document_type="lab",
                file_url="local://x",
                file_data=None,
                original_filename="note.txt",
                mime_type="text/plain",
                ocr_text="Diagnosis: ConditionY",
            )
            session.add(document)
            await session.commit()

            def boom(_texts):
                raise RuntimeError("OCR chunk for Secret Patient")

            monkeypatch.setattr(
                "app.services.documents.EmbeddingService.embed_documents",
                boom,
            )
            service = DocumentUploadService()
            with pytest.raises(HTTPException) as exc:
                await service.index_existing_document(db=session, document_id=document.id)
            assert exc.value.status_code == 500
            assert exc.value.detail == "Document indexing failed"
            assert "Secret Patient" not in str(exc.value.detail)
        await engine.dispose()

    _run(_run_index())
