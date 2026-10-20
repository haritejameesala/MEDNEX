"""Lazy faster-whisper wrapper. Audio stays in-process; never sent to Groq/cloud STT."""

from __future__ import annotations

import io
import logging
import threading
from typing import Any

from app.ai.stt.exceptions import (
    STTDisabledError,
    STTEmptyAudioError,
    STTError,
    STTInvalidAudioError,
    STTTooShortError,
    STTUnavailableError,
)
from app.config import settings

logger = logging.getLogger(__name__)

_SAMPLE_RATE = 16000
_MIN_AUDIO_BYTES = 256
_MAX_AUDIO_BYTES = 15 * 1024 * 1024
_MIN_DURATION_SECONDS = 0.2

_ALLOWED_SUFFIXES = frozenset({".wav", ".webm", ".ogg", ".opus", ".mp3", ".m4a"})
_CONTENT_TYPE_SUFFIX = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "audio/ogg": ".ogg",
    "application/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
}

_load_lock = threading.Lock()
_transcribe_lock = threading.Lock()
_service: WhisperSTTService | None = None


def audio_suffix(filename: str | None, content_type: str | None) -> str:
    """Map upload metadata to a decoder suffix. Never log `filename` (may contain PHI)."""
    if filename:
        dotted = filename.rsplit(".", maxsplit=1)
        if len(dotted) == 2:
            suffix = f".{dotted[1].lower()}"
            if suffix in _ALLOWED_SUFFIXES:
                return suffix
    media_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    return _CONTENT_TYPE_SUFFIX.get(media_type, ".webm")


def _pcm_duration_seconds(samples: Any) -> float:
    try:
        length = int(getattr(samples, "size", len(samples)))
    except TypeError:
        return 0.0
    if length <= 0:
        return 0.0
    return length / float(_SAMPLE_RATE)


def _is_runtime_unavailable(exc: BaseException) -> bool:
    if isinstance(exc, (ImportError, ModuleNotFoundError, FileNotFoundError)):
        return True
    name = type(exc).__name__.casefold()
    return "ffmpeg" in name


def decode_audio_bytes(audio_bytes: bytes, *, suffix: str, request_id: str) -> Any:
    """Decode in-memory audio to 16 kHz mono PCM. Does not write patient-named files."""
    try:
        from faster_whisper.audio import decode_audio
    except ImportError as exc:
        logger.warning(
            "STT decoder import failed request_id=%s error_type=%s",
            request_id,
            type(exc).__name__,
        )
        raise STTUnavailableError from exc

    buffer = io.BytesIO(audio_bytes)
    # Opaque name only — never a patient or original upload filename.
    buffer.name = f"stt-{request_id}{suffix}"
    buffer.seek(0)
    try:
        return decode_audio(buffer, sampling_rate=_SAMPLE_RATE)
    except STTError:
        raise
    except Exception as exc:
        logger.warning(
            "STT decode failed request_id=%s error_type=%s",
            request_id,
            type(exc).__name__,
        )
        if _is_runtime_unavailable(exc):
            raise STTUnavailableError from exc
        raise STTInvalidAudioError from exc


class WhisperSTTService:
    """PaddleOCR-style lazy singleton wrapper around faster-whisper WhisperModel."""

    def __init__(
        self,
        *,
        model_name: str | None = None,
        device: str | None = None,
        compute_type: str | None = None,
        fallback_model: str | None = None,
        enabled: bool | None = None,
    ) -> None:
        self.model_name = model_name if model_name is not None else getattr(
            settings, "stt_model", "base.en"
        )
        self.device = device if device is not None else getattr(settings, "stt_device", "cpu")
        self.compute_type = (
            compute_type
            if compute_type is not None
            else getattr(settings, "stt_compute_type", "int8")
        )
        self.fallback_model = (
            fallback_model
            if fallback_model is not None
            else getattr(settings, "stt_fallback_model", "tiny.en")
        )
        self.enabled = getattr(settings, "stt_enabled", True) if enabled is None else enabled
        self._model: Any | None = None

    @classmethod
    def from_settings(cls) -> WhisperSTTService:
        return cls()

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model

        with _load_lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                logger.warning(
                    "STT package missing",
                    extra={"error_type": type(exc).__name__},
                )
                raise STTUnavailableError from exc

            try:
                self._model = WhisperModel(
                    self.model_name,
                    device=self.device,
                    compute_type=self.compute_type,
                )
                logger.info(
                    "STT model loaded",
                    extra={
                        "stt_model": self.model_name,
                        "stt_device": self.device,
                        "stt_compute_type": self.compute_type,
                    },
                )
                return self._model
            except Exception as primary_exc:
                logger.warning(
                    "STT primary model failed",
                    extra={"error_type": type(primary_exc).__name__},
                )
                fallback = (self.fallback_model or "").strip()
                if fallback and fallback != self.model_name:
                    try:
                        self._model = WhisperModel(
                            fallback,
                            device=self.device,
                            compute_type=self.compute_type,
                        )
                        logger.info(
                            "STT fallback model loaded",
                            extra={
                                "stt_model": fallback,
                                "stt_device": self.device,
                            },
                        )
                        return self._model
                    except Exception as fallback_exc:
                        logger.warning(
                            "STT fallback model failed",
                            extra={"error_type": type(fallback_exc).__name__},
                        )
                raise STTUnavailableError from primary_exc

    def transcribe_bytes(
        self,
        audio_bytes: bytes,
        *,
        request_id: str,
        suffix: str = ".webm",
        hotwords: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        """Transcribe in-memory audio. Logs only `request_id` — never transcript or paths."""
        if not self.enabled:
            raise STTDisabledError

        if not audio_bytes:
            raise STTEmptyAudioError
        if len(audio_bytes) < _MIN_AUDIO_BYTES:
            raise STTTooShortError
        if len(audio_bytes) > _MAX_AUDIO_BYTES:
            raise STTInvalidAudioError

        logger.info("STT transcribe started request_id=%s", request_id)

        try:
            samples = decode_audio_bytes(
                audio_bytes, suffix=suffix, request_id=request_id
            )
        except STTError:
            raise
        except Exception as exc:
            logger.warning(
                "STT decode failed request_id=%s error_type=%s",
                request_id,
                type(exc).__name__,
            )
            if _is_runtime_unavailable(exc):
                raise STTUnavailableError from exc
            raise STTInvalidAudioError from exc
        duration = _pcm_duration_seconds(samples)
        if duration < _MIN_DURATION_SECONDS:
            raise STTTooShortError

        model = self._load_model()
        transcribe_kwargs: dict[str, Any] = {
            "beam_size": 5,
            "language": "en",
            "vad_filter": True,
        }
        if hotwords:
            transcribe_kwargs["hotwords"] = hotwords
        if initial_prompt:
            transcribe_kwargs["initial_prompt"] = initial_prompt

        try:
            with _transcribe_lock:
                segments, _info = model.transcribe(samples, **transcribe_kwargs)
                text = "".join(segment.text for segment in segments).strip()
        except STTError:
            raise
        except Exception as exc:
            logger.warning(
                "STT inference failed request_id=%s error_type=%s",
                request_id,
                type(exc).__name__,
            )
            if _is_runtime_unavailable(exc):
                raise STTUnavailableError from exc
            raise STTInvalidAudioError from exc

        logger.info(
            "STT transcribe finished request_id=%s char_count=%s",
            request_id,
            len(text),
        )
        return text


def get_stt_service() -> WhisperSTTService:
    """Process-wide lazy singleton. Does not download weights at import time."""
    global _service
    if _service is None:
        with _load_lock:
            if _service is None:
                _service = WhisperSTTService.from_settings()
    return _service


def reset_stt_service() -> None:
    """Test helper to drop the singleton."""
    global _service
    with _load_lock:
        _service = None


def create_default_stt_service() -> WhisperSTTService:
    return WhisperSTTService.from_settings()
