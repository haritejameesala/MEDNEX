"""STT errors with client-safe messages (no PHI, paths, or transcripts)."""

from __future__ import annotations


class STTError(Exception):
    """Base STT failure. `public_message` is safe to return to API clients."""

    status_code: int = 500
    public_message: str = "Speech recognition failed"


class STTUnavailableError(STTError):
    """Model, decoder, or runtime is missing or failed to load."""

    status_code = 503
    public_message = "Speech recognition is unavailable"


class STTInvalidAudioError(STTError):
    """Audio bytes could not be decoded or are unsupported."""

    status_code = 400
    public_message = "Audio could not be processed"


class STTEmptyAudioError(STTInvalidAudioError):
    public_message = "Audio is empty"


class STTTooShortError(STTInvalidAudioError):
    public_message = "Audio is too short"


class STTDisabledError(STTUnavailableError):
    public_message = "Speech recognition is disabled"
