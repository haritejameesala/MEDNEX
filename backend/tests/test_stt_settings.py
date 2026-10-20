import logging
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.ai.stt.hints import _medication_display_name, medication_transcription_hints
from app.config.settings import Settings


def test_stt_settings_defaults() -> None:
    settings = Settings(app_env="development", _env_file=None)
    assert settings.stt_model == "base.en"
    assert settings.stt_device == "cpu"
    assert settings.stt_compute_type == "int8"
    assert settings.stt_fallback_model == "tiny.en"
    assert settings.stt_enabled is True


def test_medication_display_name_prefers_medicine_name() -> None:
    med = SimpleNamespace(medicine_name="Metformin", name="should-not-win")
    assert _medication_display_name(med) == "Metformin"


@pytest.mark.asyncio
async def test_medication_hints_return_hotwords() -> None:
    patient_id = uuid4()
    rows = [
        SimpleNamespace(medicine_name="Lisinopril"),
        SimpleNamespace(medicine_name="Metformin"),
        SimpleNamespace(medicine_name="lisinopril"),
    ]

    class _Result:
        def scalars(self) -> SimpleNamespace:
            return SimpleNamespace(all=lambda: rows)

    class _DB:
        async def execute(self, _stmt):
            return _Result()

    hotwords, prompt = await medication_transcription_hints(
        _DB(),
        patient_id,
        request_id="req-meds",
    )
    assert hotwords is not None
    assert "Lisinopril" in hotwords
    assert "Metformin" in hotwords
    assert hotwords.lower().count("lisinopril") == 1
    assert prompt is not None
    assert "Metformin" in prompt


@pytest.mark.asyncio
async def test_medication_hints_skip_when_models_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.ai.stt.hints.medication_transcription_hints",
        medication_transcription_hints,
    )
    import builtins

    real_import = builtins.__import__

    def _blocked(name, *args, **kwargs):
        if name == "app.models":
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked)
    hotwords, prompt = await medication_transcription_hints(
        MagicMock(),
        uuid4(),
        request_id="req-nomodel",
    )
    assert hotwords is None
    assert prompt is None


@pytest.mark.asyncio
async def test_medication_hints_none_without_patient() -> None:
    hotwords, prompt = await medication_transcription_hints(
        MagicMock(),
        None,
        request_id="req-nopatient",
    )
    assert hotwords is None
    assert prompt is None


@pytest.mark.asyncio
async def test_medication_hints_logs_omit_names(caplog: pytest.LogCaptureFixture) -> None:
    patient_id = uuid4()
    rows = [SimpleNamespace(medicine_name="Lisinopril")]

    class _Result:
        def scalars(self) -> SimpleNamespace:
            return SimpleNamespace(all=lambda: rows)

    class _DB:
        async def execute(self, _stmt):
            return _Result()

    with caplog.at_level(logging.DEBUG):
        hotwords, prompt = await medication_transcription_hints(
            _DB(),
            patient_id,
            request_id="req-nolog",
        )
    assert hotwords is not None
    assert "Lisinopril" in hotwords
    combined = caplog.text
    assert "Lisinopril" not in combined
    assert prompt is not None
    assert "Lisinopril" not in combined
