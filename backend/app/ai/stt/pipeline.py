"""Request-level STT pipeline. Used by the FastAPI route; safe to unit-test without API v1."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from app.ai.stt.exceptions import STTDisabledError, STTError
from app.ai.stt.hints import medication_transcription_hints
from app.ai.stt.service import get_stt_service
from app.config import settings


async def transcribe_request(
    *,
    audio_bytes: bytes,
    request_id: str,
    suffix: str,
    patient_id: UUID | None,
    db: Any | None,
) -> str:
    """Transcribe in-memory audio, optionally biasing on current medications."""
    if not getattr(settings, "stt_enabled", True):
        raise STTDisabledError

    hotwords, initial_prompt = await medication_transcription_hints(
        db,
        patient_id,
        request_id=request_id,
    )
    service = get_stt_service()
    return await run_in_threadpool(
        service.transcribe_bytes,
        audio_bytes,
        request_id=request_id,
        suffix=suffix,
        hotwords=hotwords,
        initial_prompt=initial_prompt,
    )


def public_stt_error(exc: STTError) -> tuple[int, str]:
    """HTTP status and client-safe detail for an STT failure."""
    return exc.status_code, exc.public_message
