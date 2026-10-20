from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.ai.stt.exceptions import (
    STTDisabledError,
    STTEmptyAudioError,
    STTInvalidAudioError,
    STTTooShortError,
    STTUnavailableError,
)
from app.ai.stt.service import (
    WhisperSTTService,
    audio_suffix,
    reset_stt_service,
)


class _FakeSegment:
    def __init__(self, text: str) -> None:
        self.text = text


def _pcm(seconds: float = 1.0):
    return [0.0] * int(16000 * seconds)


@pytest.fixture(autouse=True)
def _reset_singleton() -> None:
    reset_stt_service()
    yield
    reset_stt_service()


def test_audio_suffix_uses_extension_not_patient_name() -> None:
    suffix = audio_suffix("Jane_Doe_visit_note.webm", "application/octet-stream")
    assert suffix == ".webm"


def test_audio_suffix_falls_back_to_content_type() -> None:
    assert audio_suffix(None, "audio/wav") == ".wav"
    assert audio_suffix("unknown.bin", "audio/ogg; codecs=opus") == ".ogg"


def test_transcribe_rejects_empty_audio() -> None:
    service = WhisperSTTService(enabled=True)
    with pytest.raises(STTEmptyAudioError) as exc_info:
        service.transcribe_bytes(b"", request_id="req-empty")
    assert "empty" in exc_info.value.public_message.lower()
    assert "req-empty" not in exc_info.value.public_message


def test_transcribe_rejects_too_few_bytes() -> None:
    service = WhisperSTTService(enabled=True)
    with pytest.raises(STTTooShortError):
        service.transcribe_bytes(b"RIFF", request_id="req-short")


def test_transcribe_disabled() -> None:
    service = WhisperSTTService(enabled=False)
    with pytest.raises(STTDisabledError):
        service.transcribe_bytes(b"x" * 512, request_id="req-off")


def test_transcribe_bytes_returns_text_with_mocked_model(monkeypatch: pytest.MonkeyPatch) -> None:
    service = WhisperSTTService(enabled=True)
    fake_model = MagicMock()
    fake_model.transcribe.return_value = (
        iter([_FakeSegment(" take "), _FakeSegment("metformin")]),
        SimpleNamespace(duration=1.0),
    )
    service._model = fake_model
    monkeypatch.setattr(
        "app.ai.stt.service.decode_audio_bytes",
        lambda audio_bytes, suffix, request_id: _pcm(1.0),
    )

    text = service.transcribe_bytes(
        b"x" * 512,
        request_id="req-ok",
        suffix=".wav",
        hotwords="metformin",
        initial_prompt="Medical dictation. Medications include: metformin.",
    )

    assert text == "take metformin"
    kwargs = fake_model.transcribe.call_args.kwargs
    assert kwargs["hotwords"] == "metformin"
    assert "metformin" in kwargs["initial_prompt"]


def test_transcribe_too_short_after_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    service = WhisperSTTService(enabled=True)
    service._model = MagicMock()
    monkeypatch.setattr(
        "app.ai.stt.service.decode_audio_bytes",
        lambda audio_bytes, suffix, request_id: _pcm(0.05),
    )
    with pytest.raises(STTTooShortError):
        service.transcribe_bytes(b"x" * 512, request_id="req-tiny")
    service._model.transcribe.assert_not_called()


def test_decode_error_does_not_include_filename(monkeypatch: pytest.MonkeyPatch) -> None:
    service = WhisperSTTService(enabled=True)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("failed to open /tmp/John_Doe_audio.wav")

    monkeypatch.setattr("app.ai.stt.service.decode_audio_bytes", _boom)

    with pytest.raises(STTInvalidAudioError) as exc_info:
        service.transcribe_bytes(b"x" * 512, request_id="req-decode")

    message = exc_info.value.public_message
    assert "John_Doe" not in message
    assert ".wav" not in message
    assert "/tmp/" not in message


def test_missing_faster_whisper_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    service = WhisperSTTService(enabled=True)
    monkeypatch.setattr(
        "app.ai.stt.service.decode_audio_bytes",
        lambda audio_bytes, suffix, request_id: _pcm(1.0),
    )

    import builtins

    real_import = builtins.__import__

    def _blocked(name, *args, **kwargs):
        if name.startswith("faster_whisper"):
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked)

    with pytest.raises(STTUnavailableError):
        service.transcribe_bytes(b"x" * 512, request_id="req-missing")


def test_stt_service_source_never_calls_groq() -> None:
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "app" / "ai" / "stt" / "service.py"
    text = source.read_text(encoding="utf-8")
    assert "from groq" not in text
    assert "import groq" not in text
    assert "Groq(" not in text
    assert "openai.audio" not in text.casefold()
