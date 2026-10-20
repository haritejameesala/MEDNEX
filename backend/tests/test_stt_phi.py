"""PHI leak checks for local STT (transcripts, filenames, audio paths)."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from app.ai.stt.exceptions import STTInvalidAudioError
from app.ai.stt.service import WhisperSTTService


def _pcm(seconds: float = 1.0):
    return [0.0] * int(16000 * seconds)


def test_logs_never_include_transcript_or_patient_filename(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = WhisperSTTService(enabled=True)
    fake_model = MagicMock()
    fake_model.transcribe.return_value = (
        iter([MagicMock(text="Patient Jane Doe takes warfarin")]),
        MagicMock(),
    )
    service._model = fake_model
    monkeypatch.setattr(
        "app.ai.stt.service.decode_audio_bytes",
        lambda audio_bytes, suffix, request_id: _pcm(1.0),
    )

    with caplog.at_level(logging.INFO):
        text = service.transcribe_bytes(
            b"x" * 512,
            request_id="opaque-request-id",
            suffix=".wav",
            hotwords="warfarin",
            initial_prompt="Medical dictation. Medications include: warfarin.",
        )

    assert "warfarin" in text
    combined = caplog.text
    assert "Jane Doe" not in combined
    assert "warfarin" not in combined
    assert "opaque-request-id" in combined


def test_public_error_omits_path_with_patient_name() -> None:
    err = STTInvalidAudioError()
    assert err.public_message == "Audio could not be processed"
    assert "patient" not in err.public_message.lower()
