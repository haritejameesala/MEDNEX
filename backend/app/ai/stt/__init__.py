"""Local speech-to-text for MEDNEX (faster-whisper; never cloud STT)."""

from app.ai.stt.service import WhisperSTTService, get_stt_service, reset_stt_service

__all__ = ["WhisperSTTService", "get_stt_service", "reset_stt_service"]
