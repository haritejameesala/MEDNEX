"""Visit intake: OCR text and voice transcripts write the same SQL visit shape."""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.database.schema_compat import ensure_visit_intake_columns
from app.models import (
    AIProcessing,
    Allergy,
    Document,
    LabResult,
    MedicalCondition,
    Medication,
    Patient,
    TimelineEvent,
    User,
    Visit,
)
from app.schemas import VisitIntakeTextRequest
from app.services.extraction import extract_entities
from app.services.visit_intake import VisitIntakeService

SYNTHETIC_TEXT = """
Visit date: 2026-03-15
Visit type: consultation
Chief complaint: headache
Doctor: Dr. Rivera
Hospital: City Clinic
Diagnosis: ConditionY
Medication: DrugX
Lab: Glucose 110 mg/dL
Allergy: AllergenZ
Patient A follow-up plan recorded.
"""


@pytest.fixture(autouse=True)
def _disable_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.extraction.extract_structured_json",
        lambda text: None,
    )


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


async def _seed_patient(session) -> Patient:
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
    return patient


def _visit_shape(session, visit_id: UUID) -> dict:
    async def _load() -> dict:
        visit = await session.get(Visit, visit_id)
        conditions = (
            await session.execute(
                select(MedicalCondition).where(MedicalCondition.visit_id == visit_id)
            )
        ).scalars().all()
        meds = (
            await session.execute(select(Medication).where(Medication.visit_id == visit_id))
        ).scalars().all()
        labs = (
            await session.execute(select(LabResult).where(LabResult.visit_id == visit_id))
        ).scalars().all()
        allergies = (
            await session.execute(select(Allergy).where(Allergy.visit_id == visit_id))
        ).scalars().all()
        return {
            "visit_type": visit.visit_type,
            "visit_date": visit.visit_date,
            "reason": visit.reason,
            "conditions": sorted(row.condition_name for row in conditions),
            "medications": sorted(row.medicine_name for row in meds),
            "labs": sorted(row.test_name for row in labs),
            "allergies": sorted(row.allergen for row in allergies),
        }

    return _load()


def test_default_extractor_is_shared_extract_entities() -> None:
    service = VisitIntakeService()
    assert service._extract is extract_entities


def test_ocr_and_voice_call_the_same_extractor() -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        calls: list[str] = []

        def spy(text: str) -> dict:
            calls.append(text)
            return extract_entities(text)

        async with factory() as session:
            patient = await _seed_patient(session)
            service = VisitIntakeService(extract_fn=spy)
            ocr = await service.ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="ocr",
            )
            voice = await service.ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="voice",
            )
            await session.commit()
            assert calls == [SYNTHETIC_TEXT, SYNTHETIC_TEXT]
            assert ocr.intake_modality == "document"
            assert voice.intake_modality == "voice"
            ocr_shape = await _visit_shape(session, ocr.visit_id)
            voice_shape = await _visit_shape(session, voice.visit_id)
            assert ocr_shape == voice_shape
            assert ocr_shape["conditions"] == ["ConditionY"]
            assert ocr_shape["medications"] == ["DrugX"]
            assert ocr_shape["allergies"] == ["AllergenZ"]
            assert "Glucose" in ocr_shape["labs"][0]
        await engine.dispose()

    _run(_run_test())


def test_ocr_text_writes_visit_rows() -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            patient = await _seed_patient(session)
            result = await VisitIntakeService().ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="ocr",
            )
            await session.commit()
            visit = await session.get(Visit, result.visit_id)
            assert visit is not None
            assert visit.intake_modality == "document"
            assert visit.visit_date == date(2026, 3, 15)
            assert visit.reason == "headache"
            assert visit.visit_type == "consultation"
            conditions = (
                await session.execute(
                    select(MedicalCondition).where(MedicalCondition.visit_id == visit.id)
                )
            ).scalars().all()
            assert [row.condition_name for row in conditions] == ["ConditionY"]
            meds = (
                await session.execute(select(Medication).where(Medication.visit_id == visit.id))
            ).scalars().all()
            assert [row.medicine_name for row in meds] == ["DrugX"]
            labs = (
                await session.execute(select(LabResult).where(LabResult.visit_id == visit.id))
            ).scalars().all()
            assert labs[0].test_name == "Glucose"
            assert float(labs[0].test_value) == 110.0
            allergies = (
                await session.execute(select(Allergy).where(Allergy.visit_id == visit.id))
            ).scalars().all()
            assert [row.allergen for row in allergies] == ["AllergenZ"]
            events = (
                await session.execute(
                    select(TimelineEvent).where(TimelineEvent.patient_id == patient.id)
                )
            ).scalars().all()
            assert any(event.event_type == "visit" for event in events)
            processing = (
                await session.execute(
                    select(AIProcessing).where(AIProcessing.document_id == result.document_id)
                )
            ).scalars().all()
            assert processing[0].status == "success"
        await engine.dispose()

    _run(_run_test())


def test_transcript_writes_the_same_visit_shape() -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            patient = await _seed_patient(session)
            result = await VisitIntakeService().ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="voice",
            )
            await session.commit()
            visit = await session.get(Visit, result.visit_id)
            assert visit.intake_modality == "voice"
            shape = await _visit_shape(session, result.visit_id)
            assert shape["conditions"] == ["ConditionY"]
            assert shape["medications"] == ["DrugX"]
            assert shape["allergies"] == ["AllergenZ"]
            assert shape["reason"] == "headache"
        await engine.dispose()

    _run(_run_test())


def test_extraction_failure_keeps_raw_text_on_visit() -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()

        def boom(_text: str) -> dict:
            raise RuntimeError("extractor exploded")

        async with factory() as session:
            patient = await _seed_patient(session)
            result = await VisitIntakeService(extract_fn=boom).ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="voice",
            )
            await session.commit()
            visit = await session.get(Visit, result.visit_id)
            assert result.extraction_status == "failed"
            assert visit.notes == SYNTHETIC_TEXT
            processing = (
                await session.execute(
                    select(AIProcessing).where(AIProcessing.document_id == result.document_id)
                )
            ).scalars().all()
            assert processing[0].status == "failed"
            assert processing[0].error_message == "extraction failed"
        await engine.dispose()

    _run(_run_test())


def test_ingest_logs_omit_phi(caplog: pytest.LogCaptureFixture) -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            patient = await _seed_patient(session)
            with caplog.at_level(logging.INFO):
                await VisitIntakeService().ingest(
                    db=session,
                    patient_id=patient.id,
                    raw_text=SYNTHETIC_TEXT,
                    modality="ocr",
                )
                await session.commit()
        await engine.dispose()

    _run(_run_test())
    combined = caplog.text
    assert "DrugX" not in combined
    assert "Patient A" not in combined
    assert "headache" not in combined
    assert "ConditionY" not in combined
    assert "AllergenZ" not in combined


def test_voice_audio_path_uses_whisper_mock_then_same_intake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        transcribe = AsyncMock(return_value=SYNTHETIC_TEXT)
        monkeypatch.setattr("app.ai.stt.pipeline.transcribe_request", transcribe)
        service = VisitIntakeService()
        service._storage.save = AsyncMock(return_value="audio/opaque/file.wav")
        async with factory() as session:
            patient = await _seed_patient(session)
            result = await service.ingest_voice_audio(
                db=session,
                patient_id=patient.id,
                audio_bytes=b"x" * 512,
                request_id="opaque-request-id",
                suffix=".wav",
                content_type="audio/wav",
            )
            await session.commit()
            transcribe.assert_awaited_once()
            assert transcribe.await_args.kwargs["patient_id"] == patient.id
            assert transcribe.await_args.kwargs["db"] is session
            assert result.intake_modality == "voice"
            shape = await _visit_shape(session, result.visit_id)
            assert shape["medications"] == ["DrugX"]
            visit = await session.get(Visit, result.visit_id)
            assert "DrugX" in (visit.notes or "") or visit.reason == "headache"
        await engine.dispose()

    _run(_run_test())


def test_documents_service_routes_ocr_through_visit_intake() -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "services"
        / "documents.py"
    ).read_text(encoding="utf-8")
    assert "visit_intake_service.ingest" in source
    assert "modality=\"ocr\"" in source or "modality='ocr'" in source
    assert "extract_and_store" not in source


def test_stt_visit_route_requires_auth() -> None:
    root = Path(__file__).resolve().parents[1] / "app" / "api" / "v1"
    stt_src = (root / "stt" / "router.py").read_text(encoding="utf-8")
    visits_src = (root / "visits" / "router.py").read_text(encoding="utf-8")
    assert '/visits"' in stt_src or "/visits" in stt_src
    assert "VisitIntakeService" in stt_src
    assert "Depends(get_current_user" in stt_src
    assert "Depends(get_current_user" in visits_src
    assert "VisitIntakeService" in visits_src
    assert "/intake" in visits_src
    assert "payload.modality" in visits_src


def test_intake_request_accepts_chat_save_payload() -> None:
    patient_id = UUID("00000000-0000-0000-0000-000000000001")
    payload = VisitIntakeTextRequest.model_validate(
        {
            "patient_id": str(patient_id),
            "transcript": SYNTHETIC_TEXT.strip(),
            "intake_modality": "voice",
        }
    )
    assert payload.patient_id == patient_id
    assert payload.modality == "voice"
    assert payload.text == SYNTHETIC_TEXT.strip()

    ocr_payload = VisitIntakeTextRequest.model_validate(
        {
            "patient_id": str(patient_id),
            "text": SYNTHETIC_TEXT.strip(),
            "modality": "ocr",
        }
    )
    assert ocr_payload.modality == "ocr"

    default_payload = VisitIntakeTextRequest.model_validate(
        {
            "patient_id": str(patient_id),
            "text": SYNTHETIC_TEXT.strip(),
        }
    )
    assert default_payload.modality == "voice"


def test_chat_transcript_intake_matches_ocr_shape() -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        async with factory() as session:
            patient = await _seed_patient(session)
            service = VisitIntakeService()
            ocr = await service.ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="ocr",
            )
            voice = await service.ingest_transcript(
                db=session,
                patient_id=patient.id,
                transcript=SYNTHETIC_TEXT,
                intake_modality="voice",
            )
            await session.commit()
            assert ocr.intake_modality == "document"
            assert voice.intake_modality == "voice"
            voice_doc = await session.get(Document, voice.document_id)
            assert voice_doc is not None
            assert voice_doc.file_data is None
            assert voice_doc.document_type == "voice_note"
            assert await _visit_shape(session, ocr.visit_id) == await _visit_shape(
                session, voice.visit_id
            )
        await engine.dispose()

    _run(_run_test())


def test_voice_visit_loads_hotwords_from_patient_medications(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run_test() -> None:
        engine, factory = await _session_factory()
        fake_whisper = MagicMock()
        fake_whisper.transcribe_bytes.return_value = SYNTHETIC_TEXT
        monkeypatch.setattr("app.ai.stt.pipeline.get_stt_service", lambda: fake_whisper)
        monkeypatch.setattr(
            "app.ai.stt.pipeline.settings",
            SimpleNamespace(stt_enabled=True),
        )
        service = VisitIntakeService()
        service._storage.save = AsyncMock(return_value="audio/opaque/file.wav")
        async with factory() as session:
            patient = await _seed_patient(session)
            session.add(
                Medication(
                    patient_id=patient.id,
                    medicine_name="Lisinopril",
                    status="active",
                )
            )
            await session.flush()
            with caplog.at_level(logging.INFO):
                result = await service.ingest_voice_audio(
                    db=session,
                    patient_id=patient.id,
                    audio_bytes=b"x" * 512,
                    request_id="opaque-hotwords",
                    suffix=".wav",
                    content_type="audio/wav",
                )
            await session.commit()
            kwargs = fake_whisper.transcribe_bytes.call_args.kwargs
            assert kwargs["hotwords"] is not None
            assert "Lisinopril" in kwargs["hotwords"]
            assert result.intake_modality == "voice"
            shape = await _visit_shape(session, result.visit_id)
            ocr = await service.ingest(
                db=session,
                patient_id=patient.id,
                raw_text=SYNTHETIC_TEXT,
                modality="ocr",
            )
            await session.commit()
            assert shape == await _visit_shape(session, ocr.visit_id)
        await engine.dispose()

    _run(_run_test())
    combined = caplog.text
    assert "Lisinopril" not in combined
    assert SYNTHETIC_TEXT.strip() not in combined
