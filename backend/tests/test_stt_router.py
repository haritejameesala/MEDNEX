from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.ai.stt.exceptions import (
    STTDisabledError,
    STTInvalidAudioError,
    STTUnavailableError,
)
from app.ai.stt.pipeline import public_stt_error, transcribe_request
from app.ai.stt.service import reset_stt_service


@pytest.fixture(autouse=True)
def _reset_singleton() -> None:
    reset_stt_service()
    yield
    reset_stt_service()


@pytest.mark.asyncio
async def test_pipeline_returns_text(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_service = MagicMock()
    fake_service.transcribe_bytes.return_value = "blood pressure is one twenty"
    monkeypatch.setattr("app.ai.stt.pipeline.get_stt_service", lambda: fake_service)
    monkeypatch.setattr(
        "app.ai.stt.pipeline.medication_transcription_hints",
        AsyncMock(return_value=(None, None)),
    )
    monkeypatch.setattr(
        "app.ai.stt.pipeline.settings",
        SimpleNamespace(stt_enabled=True),
    )

    result = await transcribe_request(
        audio_bytes=b"x" * 512,
        request_id="req-ok",
        suffix=".wav",
        patient_id=None,
        db=None,
    )
    assert result == "blood pressure is one twenty"
    kwargs = fake_service.transcribe_bytes.call_args.kwargs
    assert kwargs["suffix"] == ".wav"
    assert kwargs["request_id"] == "req-ok"
    assert not kwargs.get("hotwords")
    assert not kwargs.get("initial_prompt")


@pytest.mark.asyncio
async def test_pipeline_passes_medication_hints(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_service = MagicMock()
    fake_service.transcribe_bytes.return_value = "continue lisinopril"
    monkeypatch.setattr("app.ai.stt.pipeline.get_stt_service", lambda: fake_service)
    monkeypatch.setattr(
        "app.ai.stt.pipeline.settings",
        SimpleNamespace(stt_enabled=True),
    )
    patient_id = uuid4()
    db = object()
    hints = AsyncMock(
        return_value=(
            "lisinopril",
            "Medical dictation. Medications include: lisinopril.",
        )
    )
    monkeypatch.setattr("app.ai.stt.pipeline.medication_transcription_hints", hints)

    result = await transcribe_request(
        audio_bytes=b"x" * 512,
        request_id="req-meds",
        suffix=".webm",
        patient_id=patient_id,
        db=db,
    )
    assert result == "continue lisinopril"
    hints.assert_awaited_once()
    assert hints.await_args.args[0] is db
    assert hints.await_args.args[1] == patient_id
    assert hints.await_args.kwargs["request_id"] == "req-meds"
    kwargs = fake_service.transcribe_bytes.call_args.kwargs
    assert kwargs["hotwords"] == "lisinopril"
    assert kwargs["initial_prompt"] is not None


@pytest.mark.asyncio
async def test_pipeline_loads_hotwords_when_patient_id_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real hint lookup (mocked DB rows) is forwarded to Whisper."""
    rows = [SimpleNamespace(medicine_name="Lisinopril")]

    class _Result:
        def scalars(self) -> SimpleNamespace:
            return SimpleNamespace(all=lambda: rows)

    class _DB:
        async def execute(self, _stmt):
            return _Result()

    fake_service = MagicMock()
    fake_service.transcribe_bytes.return_value = "continue current therapy"
    monkeypatch.setattr("app.ai.stt.pipeline.get_stt_service", lambda: fake_service)
    monkeypatch.setattr(
        "app.ai.stt.pipeline.settings",
        SimpleNamespace(stt_enabled=True),
    )
    patient_id = uuid4()
    db = _DB()

    await transcribe_request(
        audio_bytes=b"x" * 512,
        request_id="req-load-hints",
        suffix=".wav",
        patient_id=patient_id,
        db=db,
    )
    kwargs = fake_service.transcribe_bytes.call_args.kwargs
    assert kwargs["hotwords"] is not None
    assert "Lisinopril" in kwargs["hotwords"]
    assert kwargs["initial_prompt"] is not None


def test_stt_paths_pass_patient_id_and_db() -> None:
    """Both /stt/transcribe and /stt/visits must supply hint lookup context."""
    root = Path(__file__).resolve().parents[1] / "app"
    stt_src = (root / "api" / "v1" / "stt" / "router.py").read_text(encoding="utf-8")
    pipeline_src = (root / "ai" / "stt" / "pipeline.py").read_text(encoding="utf-8")
    intake_src = (root / "services" / "visit_intake.py").read_text(encoding="utf-8")
    assert "transcribe_request(" in stt_src
    assert "patient_id=patient_id" in stt_src
    assert "db=db" in stt_src
    assert "ingest_voice_audio(" in stt_src
    assert "medication_transcription_hints(" in pipeline_src
    assert "patient_id=patient_id" in intake_src
    assert "db=db" in intake_src
    assert "transcribe_request(" in intake_src


@pytest.mark.asyncio
async def test_pipeline_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.ai.stt.pipeline.settings",
        SimpleNamespace(stt_enabled=False),
    )
    with pytest.raises(STTDisabledError):
        await transcribe_request(
            audio_bytes=b"x" * 512,
            request_id="req-off",
            suffix=".wav",
            patient_id=None,
            db=None,
        )


def test_public_error_mapping_hides_phi() -> None:
    status, detail = public_stt_error(STTInvalidAudioError())
    assert status == 400
    assert "Jane" not in detail
    assert "Doe" not in detail
    assert detail == "Audio could not be processed"

    status, detail = public_stt_error(STTUnavailableError())
    assert status == 503
    assert "ffmpeg" not in detail.lower()


def test_router_source_auth_matches_chat() -> None:
    """Chat and STT both require the reusable JWT dependency on PHI routes."""
    root = Path(__file__).resolve().parents[1] / "app" / "api" / "v1"
    chat_src = (root / "chat" / "router.py").read_text(encoding="utf-8")
    stt_src = (root / "stt" / "router.py").read_text(encoding="utf-8")
    assert "Depends(get_current_user" in chat_src
    assert "Depends(get_current_user" in stt_src
    assert "HTTPException" in stt_src


def test_http_exception_from_public_error() -> None:
    status, detail = public_stt_error(STTInvalidAudioError())
    exc = HTTPException(status_code=status, detail=detail)
    assert exc.status_code == 400
    assert "Patient_Jane_Doe_visit.wav" not in str(exc.detail)
